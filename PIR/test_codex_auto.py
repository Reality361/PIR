"""Synthetic routing and one-shot CLI handoff. Never use personal config."""
import json,os,sys,tempfile,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
import automation, codex_auto as auto, codex_cli as cli, codex_ollama as llm, router
from test_router_model import Sim
from vault import Vault

def models():
    return cli.normalize([dict(model='unit-'+k,supportedReasoningEfforts=[{'reasoningEffort':e} for e in ['low','medium','high']]) for k in ['sol','astra','mini']])

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base=Path(tmp.name).resolve()
        self.work=base/'用户 工程'
        self.work.mkdir()
        self.root=base/'PIR'
        self.store=Vault(self.root/'data'/'pir.sqlite3')
        def use(p):
            self.addCleanup(p.stop)
            return p.start()
        use(patch.object(automation,'ROOT',self.root))
        use(patch.dict(os.environ,CODEX_HOME=str(base/'home'),PIR_CALLER=str(self.work)))
        self.sim=Sim()
        use(patch('router.request',self.sim))
        self.cmd=use(patch.object(cli,'codex_command',return_value=['codex.exe']))
        self.catalog=use(patch.object(cli,'catalog',return_value=models()))
        self.launch=use(patch('subprocess.call',return_value=0))
        self.pin=self.store.path.parent/'codex-tiers.json'
        llm.configure(self.store,'hybrid','gen')
        self.sim.calls.clear()
    def route(self,text='给页面加个按钮',preview=False):
        return auto.run(self.store,self.work,text,preview)
    def test_select(self):
        for tier,name,effort in [('light','mini','low'),('standard','sol','medium'),('deep','astra','high')]:
            self.sim.tier=tier
            self.launch.reset_mock()
            self.assertEqual(self.route(),0)
            self.launch.assert_called_once_with(['codex.exe','--model','unit-'+name,'-c','model_reasoning_effort="'+effort+'"','--','给页面加个按钮'],cwd=self.work,shell=False)
    def test_guard(self):
        self.sim.tier='light'
        self.route('设计整个项目的分布式架构')
        self.assertIn('unit-astra',self.launch.call_args.args[0])
        self.assertEqual(len([x for x in self.sim.calls if x[0]=='chat']),1)
    def test_preview(self):
        self.route(preview=True)
        self.launch.assert_not_called()
        self.catalog.assert_called_once_with(['codex.exe'],self.work)
    def test_private(self):
        for q in ['','/local 记忆','/recall x','/find abc','/model hello','password=hunter22','API_KEY=test','中文'*501,'我想要 ghp_example']:
            self.assertRaises(ValueError,self.route,q)
        self.assertFalse(self.sim.calls)
        self.catalog.assert_not_called()
        self.launch.assert_not_called()
    def test_unavailable(self):
        self.sim.tier='unsure'
        self.assertRaises(ValueError,self.route)
        with patch.object(llm,'predict',side_effect=router.ModelError('超时')):
            self.assertRaises(ValueError,self.route)
        llm.configure(self.store,'off','')
        self.assertRaises(ValueError,self.route)
        self.catalog.assert_not_called()
        self.launch.assert_not_called()
    def test_missing(self):
        for choices in [[],cli.normalize([dict(model='other',isDefault=True)])]:
            self.catalog.return_value=choices
            self.assertRaises(ValueError,self.route)
        self.launch.assert_not_called()
    def test_pinned(self):
        self.pin.write_text('{"standard":"unit-astra"}',encoding='utf8')
        self.route()
        self.assertIn('unit-astra',self.launch.call_args.args[0])
        self.pin.write_text('{"standard":"removed"}',encoding='utf8')
        self.assertRaises(ValueError,self.route)
        self.launch.assert_called_once()
    def test_once(self):
        self.launch.return_value=7
        q='--help "test" & %TEMP% | $HOME'
        self.assertEqual(self.route(q),7)
        self.launch.assert_called_once()
        self.assertEqual(self.launch.call_args.args[0][-2:],['--',q])
    def test_work(self):
        self.assertEqual(auto.workdir(self.store),self.work)
        self.assertRaises(ValueError,auto.run,self.store,self.root/'data','abc')
        self.launch.assert_not_called()
    def test_process(self):
        # A real child process records arguments in a temporary workspace.
        target=self.work/'probe.py'
        target.write_text("import json,sys,pathlib\npathlib.Path('received').write_text(json.dumps(sys.argv[1:]),encoding='utf8')\n",encoding='utf8')
        self.cmd.return_value=[sys.executable,'-I','-B',str(target)]
        q='修复中文 "引号" & 100% $x'
        with patch.object(subprocess,'call',side_effect=lambda args,**kw:subprocess.run(args,timeout=8,**kw).returncode):
            self.assertEqual(self.route(q),0)
        self.assertEqual(json.loads((self.work/'received').read_bytes())[-2:],['--',q])
    def test_no_prompt_replay(self):
        with patch.object(sys.stdin,'isatty',return_value=True),patch.object(sys.stdout,'isatty',return_value=True),patch('builtins.input',return_value='开发一个计算器') as ask:
            with self.assertRaises(SystemExit) as ex:auto.main(self.store)
            self.assertEqual(ex.exception.code,0)
            ask.assert_called_once()
            self.launch.assert_called_once()
