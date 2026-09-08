import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from quota_monitor import WakeQueue, read_snapshot, reset_time
from origin_wakeup import page_matches, route_matches


class WakeQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / 'session.jsonl'
        self.now = datetime(2026, 9, 8, 18, 0, tzinfo=ZoneInfo('Asia/Hong_Kong')).timestamp()
        self.target = dict(provider='claude', id='original', channelSessionId='original',
                           sessionKey='claude:original', channel='vscode', path=str(self.path),
                           cwd=str(self.root), workspaceCwd=str(self.root), title='Test conversation')
        self.queue = WakeQueue(self.root / 'data')
        self.queue.enabled = True
        self.events = []

    def append(self, *events):
        self.events.extend(events)
        self.path.write_text(''.join(json.dumps(e) + '\n' for e in self.events))

    def error(self, ident='limit-1', message="You've hit your session limit · resets 7:40pm (Asia/Hong_Kong)"):
        return dict(type='assistant', uuid=ident, timestamp=self.now,
                    isApiErrorMessage=True, error='rate_limit', message={'content':message})

    def seed(self):
        self.append(dict(type='user', uuid='u1', message={'content':'Finish my existing work'}), self.error())
        self.queue.observe([self.target], self.now)
        return self.queue.entries['claude:original']

    def test_resolve_reset_using_error_date_not_restart_date(self):
        reset = reset_time(self.error()['message']['content'], self.now)
        self.assertEqual(datetime.fromtimestamp(reset, ZoneInfo('Asia/Hong_Kong')).isoformat(),
                         '2026-09-08T19:40:00+08:00')
        midnight = datetime(2026,9,8,23,50,tzinfo=ZoneInfo('Asia/Hong_Kong')).timestamp()
        self.assertEqual(reset_time('resets 12:10am (Asia/Hong_Kong)',midnight), midnight+1200)
        self.assertIsNone(reset_time('resets sometime', self.now))
        self.assertIsNone(reset_time('resets 7pm (Not/AZone)', self.now))

    def test_machine_reset_time_and_relative_duration(self):
        self.assertEqual(reset_time('', self.now, {'resetsAt':self.now+300}),self.now+300)
        self.assertEqual(reset_time('try again in 1h 30m', self.now), self.now+5400)

    def test_quoted_limit_and_tool_output_are_not_failures(self):
        self.append(dict(type='user',message={'content':self.error()['message']['content']}),
                    dict(type='assistant',message={'content':'The log says rate_limit; here is the fix.'}),
                    dict(type='user',message={'content':[{'type':'tool_result','content':'rate_limit'}]}))
        self.assertIsNone(read_snapshot(self.path,'claude')['blocked'])

    def test_due_after_reset_and_grace_and_survives_missing_live_session(self):
        entry = self.seed()
        self.assertIsNone(self.queue.due(entry['resetAt']))
        restored = WakeQueue(self.root/'data')
        restored.observe([], self.now+8*86400)
        self.assertEqual(restored.due(self.now+8*86400), 'claude:original')
        self.assertEqual(restored.entries['claude:original']['target']['channel'], 'vscode')

    def test_normal_completion_or_manual_continuation_invalidates_old_wakeup(self):
        self.seed()
        self.append(dict(type='user',uuid='manual',message={'content':'I continued manually'}))
        self.queue.observe([self.target],self.now+7200)
        self.assertIsNone(self.queue.due(self.now+7200))
        self.assertEqual(self.queue.entries['claude:original']['state'],'watching')

    def test_global_and_per_session_pause_prevent_send(self):
        e=self.seed()
        self.queue.enabled=False
        self.assertFalse(self.queue.eligible('claude:original',e['event']))
        self.queue.enabled=True
        self.queue.ignored.add('claude:original')
        self.queue.observe([self.target],self.now+7200)
        self.assertEqual(e['state'],'paused')
        self.assertIsNone(self.queue.due(self.now+7200))

    def test_duplicate_error_is_single_entry(self):
        self.seed()
        self.queue.observe([self.target],self.now+1)
        self.assertEqual(len(self.queue.entries),1)
        self.assertEqual(self.queue.entries['claude:original']['attempts'],0)

    def test_pause_resume_never_forgets_uncertain_submission(self):
        entry = self.seed()
        sending = self.queue.begin('claude:original', self.now)
        self.queue.finish('claude:original', sending['request'], {'status':'uncertain'}, self.now)
        self.queue.ignored.add('claude:original')
        self.queue.observe([self.target], self.now+1)
        self.assertEqual(entry['state'], 'paused')
        restored = WakeQueue(self.root/'data')
        restored.ignored.clear()
        restored.observe([self.target], self.now+7200)
        self.assertEqual(restored.entries['claude:original']['state'], 'uncertain')
        self.assertIsNone(restored.due(self.now+7200))

    def test_cancelled_for_focus_or_pause_does_not_lose_quota_wait(self):
        entry = self.seed()
        sending = self.queue.begin('claude:original', self.now)
        self.queue.finish('claude:original', sending['request'], {'status':'cancelled'}, self.now)
        self.assertEqual(entry['state'], 'waiting_page')
        self.assertEqual(self.queue.due(self.now+61), 'claude:original')

    def test_crash_after_send_intent_never_blindly_retries(self):
        self.seed()
        self.queue.begin('claude:original',self.now)
        restarted=WakeQueue(self.root/'data')
        restarted.observe([self.target],self.now+7200)
        self.assertEqual(restarted.entries['claude:original']['state'],'uncertain')
        self.assertIsNone(restarted.due(self.now+7200))

    def test_new_message_ack_and_repeat_quota_return_to_waiting(self):
        self.seed()
        e=self.queue.begin('claude:original',self.now)
        self.queue.finish('claude:original',e['request'],{'status':'submitted'},self.now)
        self.append(dict(type='user',uuid='u2',message={'content':e['text']}))
        self.queue.observe([self.target],self.now+1)
        self.assertEqual(self.queue.entries['claude:original']['state'],'running')
        self.append(self.error('limit-2'))
        self.queue.observe([self.target],self.now+2)
        self.assertEqual(self.queue.entries['claude:original']['state'],'waiting_quota')

    def test_no_ack_timeout_needs_reconciliation(self):
        self.seed();e=self.queue.begin('claude:original',self.now)
        self.queue.finish('claude:original',e['request'],{'status':'submitted'},self.now)
        self.queue.observe([self.target],self.now+41)
        self.assertEqual(self.queue.entries['claude:original']['state'],'uncertain')

    def test_draft_or_locked_screen_waits_without_consuming_model_attempt(self):
        self.seed();e=self.queue.begin('claude:original',self.now)
        self.queue.finish('claude:original',e['request'],{'status':'retry','message':'已有草稿'},self.now)
        entry=self.queue.entries['claude:original']
        self.assertEqual((entry['state'],entry['attempts']),('waiting_page',0))
        self.assertIsNone(self.queue.due(self.now+59))

    def test_sdk_rejected_and_codex_error_formats(self):
        self.append({'type':'rate_limit_event','uuid':'r1','timestamp':self.now,
                     'rate_limit_info':{'status':'rejected','resetsAt':self.now+300}})
        self.assertEqual(read_snapshot(self.path,'claude')['blocked']['reset'],self.now+300)
        self.events=[]
        self.append({'type':'event_msg','timestamp':self.now,'payload':{'type':'error','error':{'code':'usage_limit_reached','resets_at':self.now+500}}})
        self.assertEqual(read_snapshot(self.path,'codex')['blocked']['reset'],self.now+500)
        self.append({'type':'event_msg','payload':{'type':'turn_aborted'}})
        self.assertIsNone(read_snapshot(self.path,'codex')['blocked'])

    def test_terminal_does_not_use_new_cli_as_fallback(self):
        self.target['channel']='terminal'
        self.append(self.error())
        self.queue.observe([self.target],self.now)
        self.assertEqual(self.queue.entries,{})

    def test_unknown_reset_is_bounded(self):
        for attempt in range(3):
            self.append(self.error('limit-'+str(attempt), 'rate_limit'))
            self.queue.observe([self.target],self.now+attempt*600)
            e=self.queue.begin('claude:original',self.now+attempt*600)
            self.queue.finish('claude:original',e['request'],{'status':'submitted'},self.now+attempt*600)
        self.append(self.error('limit-final','rate_limit'))
        self.queue.observe([self.target],self.now+2400)
        self.assertEqual(self.queue.entries['claude:original']['state'],'needs_user')


class PageIdentityTests(unittest.TestCase):
    def test_message_link_to_target_is_not_the_page_identity(self):
        target = dict(provider='claude', id='original')
        records = [{'role':'AXLink', 'url':'vscode://Anthropic.claude-code/open?session=original'},
                   {'role':'AXWebArea', 'url':'vscode-webview://x/?extensionId=Anthropic.claude-code&session=other'}]
        self.assertFalse(page_matches(records, target, ''))

    def test_exact_session_routes(self):
        target=dict(provider='claude',id='original',channelSessionId='original')
        self.assertTrue(route_matches('vscode-webview://a/index.html?extensionId=Anthropic.claude-code&session=original',target))
        self.assertFalse(route_matches('vscode-webview://a/index.html?extensionId=Anthropic.claude-code&session=original-other',target))
        self.assertFalse(route_matches('https://example.com/?session=original',target))
        target['provider']='codex'
        self.assertTrue(route_matches('codex://threads/original',target))
        self.assertFalse(route_matches('codex://threads/wrong',target))

    def test_title_alone_never_identifies_a_session(self):
        target=dict(provider='codex',id='original',title='A distinctive test conversation')
        records=[{'role':'AXHeading','text':target['title']}]
        anchor='This is the complete last user message of this test conversation.'
        self.assertFalse(page_matches(records,target,anchor))
        records.append({'role':'AXStaticText','text':anchor})
        self.assertEqual(page_matches(records,target,anchor),'heading+message')
        self.assertFalse(page_matches(records,target,'another message with enough characters but different'))


if __name__=='__main__':
    unittest.main()
