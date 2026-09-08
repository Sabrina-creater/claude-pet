import types
import unittest
from unittest.mock import patch

from origin_wakeup import OriginalPageSender


class Node:
    def __init__(self, **attrs):
        self.attrs = attrs


class OriginalPageSenderTests(unittest.TestCase):
    """Exercise the native adapter's decisions without sending real messages."""
    def setUp(self):
        self.target = dict(provider='claude',channel='vscode',id='original',channelSessionId='original')
        self.field = Node(AXRole='AXTextArea',AXDescription='Message input',AXValue='',AXEnabled=True)
        self.send = Node(AXRole='AXButton',AXEnabled=True)
        composer = Node(AXRole='AXGroup',AXChildren=[self.field,self.send])
        self.field.attrs['AXParent']=composer
        self.area = Node(AXRole='AXWebArea',AXURL='vscode-webview://x/?extensionId=Anthropic.claude-code&session=original',AXChildren=[composer])
        self.window = Node(AXRole='AXWindow',AXChildren=[self.area])
        self.root = Node(AXWindows=[self.window],AXFocusedUIElement=self.field)
        self.pressed=[];self.typed=[];self.opened=[]
        self.app=types.SimpleNamespace(processIdentifier=lambda:123,activateWithOptions_=lambda _:True)
        workspace=types.SimpleNamespace(frontmostApplication=lambda:self.app)
        self.AX=types.SimpleNamespace(
            AXUIElementCreateApplication=lambda pid:self.root,
            AXUIElementSetMessagingTimeout=lambda *a:None,
            AXUIElementCopyAttributeValue=lambda node,key,out:(0,node.attrs.get(key)),
            AXUIElementSetAttributeValue=self.set_attr,
            AXUIElementPerformAction=self.perform,
            AXIsProcessTrusted=lambda:True)
        self.AppKit=types.SimpleNamespace(
            NSRunningApplication=types.SimpleNamespace(runningApplicationsWithBundleIdentifier_=lambda bid:[self.app]),
            NSWorkspace=types.SimpleNamespace(sharedWorkspace=lambda:workspace),
            NSApplicationActivateIgnoringOtherApps=1)
        self.Quartz=types.SimpleNamespace(
            CGSessionCopyCurrentDictionary=lambda:{'kCGSSessionOnConsoleKey':True},
            CGEventCreateKeyboardEvent=lambda a,b,down:{'down':down},
            CGEventKeyboardSetUnicodeString=lambda event,count,text:event.update(text=text),
            CGEventPostToPid=self.post)
        self.sender=OriginalPageSender(lambda target:self.opened.append(target))
        self.modules=patch.dict('sys.modules',ApplicationServices=self.AX,AppKit=self.AppKit,Quartz=self.Quartz)
        self.modules.start();self.addCleanup(self.modules.stop)
        sleep=patch('origin_wakeup.time.sleep');sleep.start();self.addCleanup(sleep.stop)

    def set_attr(self,node,key,value):
        node.attrs[key]=value
        return 0

    def perform(self,node,action):
        if action=='AXPress':self.pressed.append(node)
        return 0

    def post(self,pid,event):
        if event.get('text'):
            self.field.attrs['AXValue']+=event['text']
            self.typed.append(event['text'])

    def test_sends_to_verified_field_and_only_its_send_button(self):
        answer=self.sender.send(self.target,'Continue this original conversation.', '', lambda:True)
        self.assertEqual(answer['status'],'submitted')
        self.assertEqual(self.pressed,[self.send])
        self.assertEqual(''.join(self.typed),'Continue this original conversation.')

    def test_existing_draft_is_never_overwritten(self):
        self.field.attrs['AXValue']='A user draft'
        answer=self.sender.send(self.target,'Continue', '', lambda:True)
        self.assertEqual(answer['status'],'retry')
        self.assertEqual(self.typed,[])
        self.assertEqual(self.pressed,[])

    def test_preparation_checks_but_never_types_or_sends(self):
        answer=self.sender.send(self.target,'Continue', '', lambda:True,prepare_only=True)
        self.assertEqual(answer['status'],'prepared')
        self.assertFalse(self.pressed or self.typed)

    def test_user_switches_session_during_input_never_submits(self):
        def change_after_input(pid,event):
            self.post(pid,event)
            if event.get('text'):
                self.area.attrs['AXURL']='vscode-webview://x/?extensionId=Anthropic.claude-code&session=other'
        self.Quartz.CGEventPostToPid=change_after_input
        answer=self.sender.send(self.target,'A sufficiently long continuation message to span chunks.', '', lambda:True)
        self.assertEqual(answer['status'],'uncertain')
        self.assertEqual(self.pressed,[])

    def test_user_continued_before_lookup_cancels_without_opening(self):
        answer=self.sender.send(self.target,'Continue','',lambda:False)
        self.assertEqual(answer['status'],'cancelled')
        self.assertFalse(self.opened or self.typed or self.pressed)

    def test_screen_locked_does_not_open_or_send(self):
        self.Quartz.CGSessionCopyCurrentDictionary=lambda:{'CGSSessionScreenIsLocked':True}
        answer=self.sender.send(self.target,'Continue','',lambda:True)
        self.assertEqual(answer['status'],'retry')
        self.assertFalse(self.opened or self.typed or self.pressed)


if __name__=='__main__':unittest.main()
