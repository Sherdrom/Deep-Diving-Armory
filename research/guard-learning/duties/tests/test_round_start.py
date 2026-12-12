from unittest import TestCase
from unittest.mock import Mock, call, patch

from harness import native


EXCEPTION = ("Coroutine Barotrauma.Networking.GameServer+<StartGame>d__125 threw an exception: "
             "Could not select EventManager settings (level not set).\n   at Barotrauma.EventManager.SelectSettings()")


def lobby(**changes):
    return dict(clientCount=0,pid=400,seq=44,inRound=False) | changes


class StartTests(TestCase):
    def setUp(self):
        self.m = Mock()
        self.m.health.return_value = lobby()
        timer = patch.object(native.time,"sleep")
        self.sleep = timer.start()
        self.addCleanup(timer.stop)

    def test_new_start_coroutine_error_stops_before_retry(self):
        self.m.call.side_effect = [{},dict(health=lobby(seq=47)),
                                   dict(entries=[dict(seq=45,text=EXCEPTION,level="error")],seq=47)]
        with self.assertRaisesRegex(RuntimeError,r"Round start failed .*seed 21.*EventManager") as err:
            native.start(self.m,"test",21)
        self.assertNotIn("\n",str(err.exception))
        self.m.call.assert_called_with("get_console_logs",since=44,level="error",query="GameServer+<StartGame>")
        self.sleep.assert_not_called()
        self.m.command.assert_not_called()

    def test_old_warning_other_failure_and_stale_process_are_not_a_failed_start(self):
        entries = [dict(seq=44,level="error",text=EXCEPTION),dict(seq=45,level="warning",text=EXCEPTION),
                   dict(seq=46,level="error",text=EXCEPTION.replace("StartGame","StartSomething"))]
        self.m.call.side_effect = [{},dict(health=lobby(seq=46)),dict(entries=entries,seq=47),
                                   dict(health=lobby(seq=47)),dict(health=lobby(seq=50,pid=401)),
                                   dict(health=lobby(seq=53,inRound=True)),{}]
        native.start(self.m,"test",21)
        self.assertEqual(self.sleep.call_count,3)
        self.assertEqual(sum(c.args[0]=="get_console_logs" for c in self.m.call.call_args_list),1)
        self.m.command.assert_called_once_with("enablecheats")
        self.m.call.assert_called_with("pause_game",paused=True)

    def test_older_server_can_load_without_log_queries(self):
        self.m.health.return_value = {"clientCount":0}
        self.m.call.side_effect = [{},dict(health=lobby()),dict(health=lobby(inRound=True)),{}]
        native.start(self.m,"test",21)
        self.assertEqual(self.m.call.call_args_list[1:],[call("game_status"),call("game_status"),
                                                          call("pause_game",paused=True)])

    def test_diagnostic_error_preserves_normal_deadline(self):
        self.m.call.side_effect = [{},dict(health=lobby(seq=46)),RuntimeError("unsupported"),
                                   dict(health=lobby(seq=47))]
        with patch.object(native.time,"monotonic",side_effect=[0,1,2,91]):
            with self.assertRaisesRegex(RuntimeError,"Round start timed out"):
                native.start(self.m,"test",21)
        self.assertEqual(self.sleep.call_count,2)
