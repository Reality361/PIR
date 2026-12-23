import unittest
from unittest.mock import patch
import test_dialog
class Permissions(unittest.TestCase):
    def flow(self,turn,reply):
        t=test_dialog.Protocol()
        t.setUp()
        t.s.ask.return_value=reply
        t.s.events.put(dict(id=88,method='item/permissions/requestApproval',params=dict(threadId='a',turnId=turn,permissions={'fileSystem':{'write':['/tmp/demo']}})))
        t.start()
        t.end()
        t.run_turn()
        return t.s.ask.call_count,t.s.send.call_args.args[0]['result']
    def test_early(self):
        count,r=self.flow('one','yes')
        self.assertEqual(count,1)
        self.assertTrue(r['permissions'])
        self.assertEqual(r['scope'],'turn')
    def test_stale(self):
        count,r=self.flow('wrong','yes')
        self.assertEqual((count,r['permissions']),(0,{}))
    def test_default_no(self):
        count,r=self.flow('one','')
        self.assertEqual((count,r['permissions']),(1,{}))
    def test_workspace(self):
        t=test_dialog.Tests()
        t.setUp()
        self.addCleanup(t.doCleanups)
        with patch('builtins.input',return_value='WRITE'),patch.object(t.fake,'call',return_value=dict(thread=dict(id='tmp',cwd=str(t.work)),sandbox=dict(type='workspaceWrite'),approvalPolicy='on-request')) as fn:
            t.d.dispatch('/workspace')
            self.assertEqual(fn.call_args.args[1]['sandbox'],'workspace-write')
            self.assertEqual(t.d.tid,'tmp')
            self.assertFalse(t.fake.sent)
