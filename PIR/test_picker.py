"""Replay a six-row app-server snapshot and a larger, differently ordered picker."""
import datetime as dt
import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import picker,codex_cli as cli,codex_dialog as dialog,codex_auto as auto,codex_workbench as web
from test_dialog import Fake
from vault import Vault

NAMES=['gpt-'+n for n in '6.3-astra 6.2-sol 6.2-astra 6.1-terra 6.1-sol 6-astra 6-sol 6-luna 5.6-sol 5.6-terra 5.6-luna 5.5'.split()]
SIX=cli.normalize([dict(model=NAMES[i],isDefault=i==3) for i in (3,4,5,6,7,10)])
def fixture(names):
    return dict(models=[dict(slug=n,visibility='list',supported_reasoning_levels=[dict(effort=e) for e in ('low','medium','high')]) for n in names])

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.work=self.root/'code'
        self.work.mkdir()
        self.v=Vault(self.root/'data'/'pir.sqlite3')
        self.home=self.root/'home'
        self.home.mkdir()
        p=patch.dict(os.environ,{'CODEX_HOME':str(self.home)},clear=False)
        p.start()
        self.addCleanup(p.stop)
        # Ignore ancestor Codex configurations when replaying the offline catalog.
        read_config=cli.read_config
        profile_config=self.home/'config.toml'
        config=patch.object(cli,'read_config',side_effect=lambda path: read_config(path) if path==profile_config else b'')
        config.start()
        self.addCleanup(config.stop)
        self.native=fixture(NAMES)
        self.calls=[]
        def run(cmd,work,env,*args,**kwargs):
            self.calls.append(args)
            if args==('--version',):return b'codex-cli 0.163.0',b''
            if args==('login','status'):return b'',b'Logged in using ChatGPT'
            if args==('debug','models'):return json.dumps(self.native).encode(),b''
            if args==('debug','models','--bundled'):return json.dumps(fixture([x['name'] for x in SIX])).encode(),b''
            raise AssertionError(args)
        p=patch.object(picker,'run',side_effect=run)
        p.start()
        self.addCleanup(p.stop)
        self.full=picker.visible(self.native,SIX)
    def discover(self):return picker.discover(['cli'],self.work,SIX,env={})
    def cache(self,age=60,version='0.163.0'):
        d=fixture(NAMES)
        d.update(fetched_at=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=age)).isoformat(),client_version=version)
        (self.home/'models_cache.json').write_text(json.dumps(d))
    def test_replay(self):
        m=self.discover()
        self.assertEqual([r['name'] for r in m],NAMES)
        self.assertEqual(m.info['rpcCount'],6)
        self.assertEqual([auto.choose(self.v,list(reversed(m)),k) for k in auto.TIERS],
            [('gpt-6-luna','low'),('gpt-6.2-sol','medium'),('gpt-6.3-astra','high')])
    def test_numeric(self):
        m=cli.normalize([{'model':'gpt-6.9-astra'},{'model':'gpt-6.10-astra'}])
        self.assertEqual(cli.select('deep',m)[0],'gpt-6.10-astra')
    def test_hidden(self):
        self.native['models']+=[dict(slug='gpt-9-astra',visibility='hide'),dict(slug='xx'),dict(slug='bad name',visibility='list'),dict(slug='--arg',visibility='list')]
        self.assertEqual(self.discover(),self.full)
    def test_stale(self):
        self.native={}
        for age,v in [(400,'0.163.0'),(15,'0.155.0'),(-55,'0.163.0')]:
            self.cache(age,v)
            self.assertEqual(self.discover(),SIX)
    def test_cached(self):
        self.native={}
        self.cache()
        self.assertEqual(self.discover(),self.full)
    def test_bundled(self):
        self.native=fixture([m['name'] for m in SIX])
        self.cache()
        self.assertEqual(self.discover(),self.full)
    def test_custom(self):
        (self.home/'config.toml').write_text('model_provider="fixture"')
        self.assertEqual(self.discover(),SIX)
        self.assertNotIn(('debug','models'),self.calls)
    def test_windows(self):
        npm=self.root/'npm'
        js=npm/'node_modules/@openai/codex/bin/codex.js'
        js.parent.mkdir(parents=True)
        js.touch()
        (npm/'codex.cmd').touch()
        for f in ('codex.exe','node.exe'):(self.work/f).touch()
        self.assertEqual(cli.windows_command([npm,self.work]),[str(self.work/'node.exe'),str(js)])
        self.assertEqual(cli.windows_command([self.work,npm]),[str(self.work/'codex.exe')])
    def test_pin(self):
        (self.v.path.parent/'codex-tiers.json').write_text('{"deep":"gpt-6-astra"}')
        self.assertEqual(auto.choose(self.v,self.full,'deep')[0],'gpt-6-astra')
        with patch.object(web,'catalog',return_value=self.full):
            self.assertIn('Pinned',web.catalog_view(self.v)['tiers'][2])
    def test_workbench(self):
        with patch.object(cli,'rpc_catalog',return_value=SIX),patch.object(cli,'codex_command',return_value=['cli']),patch.object(web,'checked'):
            data=web.catalog_view(self.v)
            self.assertEqual(len(data['models']),12)
            self.assertIn('gpt-6.3-astra / high',data['tiers'][2])
            self.assertEqual(web.plan(self.v,'严格证明归并排序的时间复杂度','')['model'],NAMES[0])
            self.assertEqual(web.plan(self.v,'严格证明归并排序的时间复杂度',NAMES[2])['model'],NAMES[2])
    def test_dialog(self):
        stub=Fake(self.work)
        stub.cmd=['cli']
        with patch.object(picker,'default_provider',return_value=True),patch.object(dialog.automation,'ROOT',self.root/'PIR'):
            d=dialog.Dialog(self.v,self.work,stub,lambda x:None)
            d.dispatch('/models')
            self.assertFalse(stub.sent)
            d.dispatch('/standard 说明一下')
            d.dispatch('/deep 继续证明')
            self.assertEqual(stub.sent[-1][:3],('demo-1',NAMES[0],'high'))
            d.dispatch('/map deep gpt-6-astra')
            self.assertEqual(d.resolve('deep')[0],NAMES[5])
    def test_effort(self):
        self.native['models'][0]['supported_reasoning_levels']=[dict(effort='medium')]
        self.assertEqual(auto.choose(self.v,self.discover(),'deep'),(NAMES[0],'medium'))
    def test_older(self):
        self.native={}
        self.assertEqual(auto.choose(self.v,self.discover(),'deep')[0],NAMES[5])
        self.assertFalse((self.home/'models_cache.json').exists())
