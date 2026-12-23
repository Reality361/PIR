import unittest,io,os,contextlib
from unittest.mock import patch
import test_dialog
from dialog_center import Center,base
from console_ui import Screen
from dialog_input import Composer

class Config(unittest.TestCase):
    def setUp(self):
        t=test_dialog.Tests()
        t.setUp()
        self.addCleanup(t.doCleanups)
        self.t=t
        self.d=t.d
        self.c=Center(t.store,t.out.append)
        self.c.activate('default')
        self.c.expected='fixture'
        self.d.center=self.c
    def runop(self,s):self.assertTrue(self.c.manage(self.d,s))
    def test_sol(self):
        self.runop('/map standard gpt-6.2-sol')
        self.runop('/models')
        self.d.dispatch('/standard hello')
        self.assertEqual(self.t.fake.sent[0][1:3],('gpt-6.2-sol','medium'))
    def test_ultra(self):
        self.runop('/map ultra custom-v1')
        self.d.dispatch('/ultra demo')
        self.assertEqual(self.t.fake.sent[0][1:3],('custom-v1','xhigh'))
    def test_save(self):
        self.runop('/map light customer')
        self.runop('/effort light high')
        self.runop('/save')
        self.c.add('demo','https://example.com/v1','DEMO_KEY')
        self.c.activate('demo')
        self.assertFalse(self.c.data)
        self.c.activate('default')
        self.assertEqual(self.c.data['pins']['light'],'customer')
        self.assertEqual(self.d.resolve('light'),('customer','high'))
    def test_block(self):
        self.c.expected='different'
        with self.assertRaises(ValueError):self.d.dispatch('/standard hi')
        self.assertFalse(self.t.fake.sent)
    def test_budget(self):
        with patch('builtins.input',return_value=''),patch('dialog_center.probe') as p:
            self.runop('/test-models gpt-6.2-sol')
            p.assert_not_called()
    def test_backup(self):
        self.runop('/map deep main')
        self.runop('/backup deep alt')
        self.c.results={'main':'403 无权限'}
        with self.assertRaises(ValueError):self.d.resolve('deep')
        self.c.results['alt']='Passed'
        self.assertEqual(self.d.resolve('deep')[0],'alt')
    def test_cmd(self):
        for s in ['/provider official','/config','/models remote','/save','/effort light low']:
            self.assertEqual(Composer().feed(s),s)
    def test_url(self):
        for s in ['http://example.com','https://k@example.com','https://example.com/?key=k']:
            with self.assertRaises(ValueError):base(s)
    def test_stream(self):
        o=io.StringIO()
        with contextlib.redirect_stdout(o):
            s=Screen()
            s.color=True
            s.delta('## demo\n**te')
            s.delta('st**\n```py\nx=1\n```\n')
            s.finish()
        self.assertIn('test',o.getvalue())
        self.assertNotIn('**',o.getvalue())
