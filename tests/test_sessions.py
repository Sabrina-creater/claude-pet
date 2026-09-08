import json
import os
import shlex
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import pet


def write_jsonl(path, entries):
    path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries))


class CodexSessionTests(unittest.TestCase):
    def test_parse_codex_rollout_reads_model_host_and_running_state(self):
        with tempfile.TemporaryDirectory() as td:
            rollout = Path(td) / "rollout.jsonl"
            write_jsonl(rollout, [
                {"type": "session_meta", "payload": {
                    "id": "codex-1", "originator": "Codex Desktop", "source": "vscode"}},
                {"type": "turn_context", "payload": {"model": "gpt-test"}},
                {"type": "event_msg", "payload": {"type": "task_started"}},
                {"type": "event_msg", "payload": {
                    "type": "agent_message", "message": "正在处理"}},
            ])

            parsed = pet.parse_codex_rollout(rollout)

            self.assertTrue(parsed["active"])
            self.assertEqual(parsed["model"], "gpt-test")
            self.assertEqual(parsed["preview"], "正在处理")
            self.assertEqual(pet.codex_host(parsed, "vscode"), "Codex App")

    def test_build_codex_sessions_normalizes_provider_and_respects_hidden(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / ".codex"
            root.mkdir()
            rollout = root / "rollout.jsonl"
            write_jsonl(rollout, [
                {"type": "session_meta", "payload": {
                    "id": "codex-2", "originator": "Codex CLI", "source": "cli"}},
                {"type": "event_msg", "payload": {"type": "task_started"}},
                {"type": "event_msg", "payload": {
                    "type": "agent_message", "message": "结果预览"}},
            ])
            now = int(time.time())
            db = sqlite3.connect(root / "state_5.sqlite")
            db.execute("""
                CREATE TABLE threads (
                    id TEXT PRIMARY KEY, rollout_path TEXT, updated_at INTEGER,
                    recency_at INTEGER, source TEXT, model_provider TEXT, cwd TEXT,
                    title TEXT, preview TEXT, archived INTEGER, git_branch TEXT,
                    model TEXT, agent_role TEXT, thread_source TEXT, name TEXT
                )
            """)
            db.execute("""
                INSERT INTO threads VALUES
                (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, NULL, NULL, NULL)
            """, ("codex-2", str(rollout), now, now, "cli", "openai", td,
                  "测试会话", "索引预览", "main", "gpt-test"))
            db.commit()
            db.close()

            with mock.patch.object(pet, "CODEX_DIR", root):
                sessions = pet.build_codex_sessions({})
                hidden = pet.build_codex_sessions({}, {"codex:codex-2"})

            self.assertEqual(len(sessions), 1)
            session = sessions[0]
            self.assertEqual(session["provider"], "codex")
            self.assertEqual(session["sessionKey"], "codex:codex-2")
            self.assertEqual(session["model"], "gpt-test")
            self.assertEqual(session["status"], "running")
            self.assertFalse(session["canChat"])
            self.assertFalse(session["closable"])
            self.assertEqual(session["channel"], "terminal")
            self.assertEqual(session["channelName"], "终端")
            self.assertEqual(session["workspaceCwd"], td)
            self.assertEqual(hidden, [])

    def test_build_codex_sessions_skips_subagent_threads(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / ".codex"
            root.mkdir()
            rollout = root / "rollout.jsonl"
            write_jsonl(rollout, [
                {"type": "session_meta", "payload": {"source": "vscode"}},
                {"type": "event_msg", "payload": {"type": "task_complete"}},
            ])
            now = int(time.time())
            db = sqlite3.connect(root / "state_5.sqlite")
            db.execute("""
                CREATE TABLE threads (
                    id TEXT PRIMARY KEY, rollout_path TEXT, updated_at INTEGER,
                    recency_at INTEGER, source TEXT, cwd TEXT, title TEXT,
                    archived INTEGER, agent_role TEXT, thread_source TEXT
                )
            """)
            db.execute("INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?, ?, 0, NULL, ?)",
                       ("subagent-1", str(rollout), now, now, "vscode", td,
                        "后台子任务", "subagent"))
            db.commit()
            db.close()

            with mock.patch.object(pet, "CODEX_DIR", root):
                self.assertEqual(pet.build_codex_sessions({}), [])

    def test_terminal_resume_command_quotes_paths_and_uses_provider_cli(self):
        with tempfile.TemporaryDirectory(prefix="pet project ") as td:
            codex = pet.terminal_resume_command(
                "codex", td, "session id", codex_path="/Applications/ChatGPT.app/codex")
            claude = pet.terminal_resume_command(
                "claude", td, "session id", claude_path="/tmp/claude cli")

        self.assertEqual(shlex.split(codex.split("&&", 1)[1]),
                         ["/Applications/ChatGPT.app/codex", "resume", "session id"])
        self.assertEqual(shlex.split(claude.split("&&", 1)[1]),
                         ["/tmp/claude cli", "--resume", "session id"])
        self.assertIn("cd '", codex)

    def test_codex_channel_prefers_desktop_originator_over_vscode_db_source(self):
        desktop = pet.codex_channel(
            {"originator": "Codex Desktop", "source": "vscode"}, "vscode", "thread-1")
        vscode = pet.codex_channel(
            {"originator": "Codex VS Code", "source": "vscode"}, "vscode", "thread-2")

        self.assertEqual(desktop["channel"], "app")
        self.assertEqual(desktop["channelName"], "Codex App")
        self.assertEqual(vscode["channel"], "vscode")


class SessionChannelTests(unittest.TestCase):
    def test_legacy_codex_hidden_session_is_restored(self):
        session = {
            "id": "codex-app-1", "sessionKey": "codex:codex-app-1",
            "provider": "codex", "lastActive": 100,
        }

        visible, restored = pet.filter_hidden_sessions(
            [session], {"codex:codex-app-1"})

        self.assertEqual(visible, [session])
        self.assertEqual(restored, {"codex:codex-app-1"})

    def test_hidden_session_returns_only_after_new_activity(self):
        session = {
            "id": "codex-app-2", "sessionKey": "codex:codex-app-2",
            "provider": "codex", "lastActive": 100,
        }
        hidden = {"codex:codex-app-2"}
        markers = {"codex:codex-app-2": 100}

        visible, restored = pet.filter_hidden_sessions([session], hidden, markers)
        self.assertEqual(visible, [])
        self.assertEqual(restored, set())

        session["lastActive"] = 101
        visible, restored = pet.filter_hidden_sessions([session], hidden, markers)
        self.assertEqual(visible, [session])
        self.assertEqual(restored, {"codex:codex-app-2"})

    def test_legacy_claude_hidden_session_stays_hidden(self):
        session = {
            "id": "claude-1", "sessionKey": "claude:claude-1",
            "provider": "claude", "lastActive": 100,
        }

        visible, restored = pet.filter_hidden_sessions(
            [session], {"claude:claude-1"})

        self.assertEqual(visible, [])
        self.assertEqual(restored, set())

    def test_claude_empty_vscode_process_is_not_a_visible_session(self):
        with tempfile.TemporaryDirectory() as td:
            projects = Path(td) / "projects"
            projects.mkdir()
            live = {"empty-session": {
                "entrypoint": "claude-vscode",
                "cwd": "/tmp/workspace-a",
            }}
            with mock.patch.object(pet, "PROJECTS_DIR", projects), \
                    mock.patch.object(pet, "live_sessions", return_value=live):
                sessions = pet.build_claude_sessions({})

        self.assertEqual(sessions, [])

    def test_claude_session_keeps_vscode_workspace_separate_from_transcript_cwd(self):
        with tempfile.TemporaryDirectory() as td:
            projects = Path(td) / "projects"
            transcript_dir = projects / "project-a"
            transcript_dir.mkdir(parents=True)
            transcript = transcript_dir / "claude-1.jsonl"
            write_jsonl(transcript, [{
                "type": "user", "cwd": "/workspace-a/packages/api",
                "message": {"content": "继续开发"},
            }])
            live = {"claude-1": {
                "entrypoint": "claude-vscode",
                "cwd": "/workspace-a",
            }}
            with mock.patch.object(pet, "PROJECTS_DIR", projects), \
                    mock.patch.object(pet, "live_sessions", return_value=live):
                sessions = pet.build_claude_sessions({})

        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["cwd"], "/workspace-a/packages/api")
        self.assertEqual(sessions[0]["workspaceCwd"], "/workspace-a")

    def test_claude_desktop_uses_app_session_mapping(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            index_dir = root / "account" / "org"
            index_dir.mkdir(parents=True)
            (index_dir / "local_app-session.json").write_text(json.dumps({
                "sessionId": "local_app-session",
                "cliSessionId": "cli-session",
            }))
            with mock.patch.object(pet, "CLAUDE_APP_CODE_SESSIONS_DIR", root):
                pet._claude_app_session_index.update(stamp=None, sessions={})
                channel = pet.claude_channel("claude-desktop", "cli-session")

        self.assertEqual(channel["channel"], "app")
        self.assertEqual(channel["channelName"], "Claude App")
        self.assertEqual(channel["channelSessionId"], "local_app-session")
        self.assertTrue(channel["channelExact"])

    def test_claude_vscode_is_not_mislabeled_as_terminal(self):
        channel = pet.claude_channel("claude-vscode", "cli-session")

        self.assertEqual(channel["channel"], "vscode")
        self.assertEqual(channel["channelName"], "VS Code")
        self.assertEqual(channel["channelSessionId"], "cli-session")

    def test_session_open_urls_target_exact_client_routes(self):
        self.assertEqual(
            pet.session_open_url("codex", "app", "thread-id"),
            "codex://threads/thread-id")
        self.assertEqual(
            pet.session_open_url("codex", "vscode", "thread-id"),
            "vscode://openai.chatgpt/local/thread-id")
        self.assertEqual(
            pet.session_open_url("claude", "app", "local_app-id"),
            "claude://claude.ai/code/local_app-id")
        self.assertEqual(
            pet.session_open_url("claude", "vscode", "session id"),
            "vscode://Anthropic.claude-code/open?session=session+id")

    def test_vscode_workspace_command_preserves_path_with_spaces(self):
        with tempfile.TemporaryDirectory(prefix="workspace a ") as td:
            command = pet.vscode_workspace_command(td, "/usr/bin/true")

        self.assertEqual(command, ["/usr/bin/true", td])


if __name__ == "__main__":
    unittest.main()
