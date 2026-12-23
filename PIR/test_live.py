"""PIR 0.4.2. Only synthetic responses, simulated local generation and temporary DBs."""
from pathlib import Path
from unittest.mock import patch
import unittest,io,json,tempfile
import deepseek,router
from vault import Vault

KEY='dummy-key-for-stream-test'
USE=dict(prompt_tokens=121,completion_tokens=12411,completion_tokens_details={'reasoning_tokens':10539})

def packet(delta,finish=None,usage=None):
    item=dict(choices=[dict(index=0,delta=delta,finish_reason=finish)],usage=usage)
    return b'data: '+json.dumps(item,ensure_ascii=False).encode()+b'\n\n'

def pieces(content='归并排序',end='stop'):
    return (b': keep-alive\n\n'+packet({'role':'assistant','content':''})
            +packet(dict(reasoning_content='private-reasoning'))
            +packet(dict(content=content))+packet({},end,USE)+b'data: [DONE]\n\n')

class TestLive(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.v=Vault(Path(d.name)/'test.db')
        self.g=self.v.cloud
        self.g.configure(dict(storage='session',key=KEY,enabled=True,auto=True,fallback=True,
                              limit=16384,daily='2',monthly='30'))
        self.events=[]
        mock=patch.object(deepseek.http.client,'HTTPSConnection')
        self.addCleanup(mock.stop)
        self.conn=mock.start().return_value
        self.response=self.conn.getresponse.return_value
        self.response.status=200
        self.response.getheader.return_value='text/event-stream; charset=utf-8'

    def prepare(self,**opts):
        r=self.g.run(dict(query='/deep 归并排序',privacy=1))['review']
        return self.g.quote(dict(draft=r['draft'],question=r['question'],live=True,**opts))

    def request(self,raw,**opts):
        self.response.readline.side_effect=io.BytesIO(raw).readline
        self.quote=self.prepare(**opts)
        return self.g.send(dict(ticket=self.quote['ticket'],confirm=True),self.record)

    def record(self,stage,**kwargs):
        self.events.append(dict(stage=stage,**kwargs))

    def test_phases_and_usage(self):
        result=self.request(pieces())
        self.assertEqual([x['stage'] for x in self.events],['connecting','waiting','connected','thinking','writing'])
        self.assertEqual(result['answer'],'归并排序')
        self.assertEqual(result['reasoning'],10539)
        self.assertEqual(result['amount'],336186)
        self.assertEqual(self.g.status()['spent']['day'],336186)
        self.assertNotIn('private-reasoning',str(self.events)+str(result))
        self.assertNotIn(b'private-reasoning',self.v.path.read_bytes())
        self.assertEqual(json.loads(self.conn.request.call_args.args[2]),self.quote['body'])
        self.assertEqual(self.quote['body']['stream_options'],dict(include_usage=True))

    def test_interrupted_preserves_partial(self):
        self.v.settings(dict(answer='fake'))
        with patch.object(router,'generate',side_effect=AssertionError):
            result=self.request(packet(dict(content='部分回答'))+b'data: {"truncated')
        self.assertEqual(result['ended'],'interrupted')
        self.assertEqual(result['answer'],'部分回答')
        self.assertFalse(result['fallback'])
        self.assertEqual(result['amount'],self.quote['amount'])
        self.conn.request.assert_called_once()

    def test_local_event_precedes_fallback(self):
        self.v.settings(dict(answer='fake'))
        def local(*args):
            self.assertEqual(self.events[-1]['stage'],'local')
            self.assertEqual(self.events[-1]['model'],'fake')
            self.assertNotIn('private-reasoning',str(args))
            return '本机结果'
        with patch.object(router,'generate',side_effect=local):
            result=self.request(pieces('',end='length'))
        self.assertTrue(result['fallback'])
        self.assertEqual(result['answer'],'本机结果')
        self.assertIsNotNone(result['local_ms'])
        self.assertEqual(result['ended'],'length')

    def test_broken_before_text(self):
        result=self.request(packet(dict(reasoning_content='private-reasoning')))
        self.assertEqual(result['status'],'Stream ended without an answer')
        self.assertEqual(result['answer'],'')
        self.conn.request.assert_called_once()

    def test_fragmented_key_not_exposed(self):
        raw=packet(dict(content='A'+KEY[:12]))+packet(dict(content=KEY[12:]+'Z'))+packet({},'stop',USE)+b'data: [DONE]\r\n'
        result=self.request(raw)
        self.assertEqual(result['answer'],'A[key]Z')
        self.assertEqual(''.join(x.get('text','') for x in self.events),'A[key]Z')

    def test_json_compat(self):
        self.response.getheader.return_value='application/json'
        self.response.read.return_value=json.dumps(dict(choices=[dict(message=dict(content='文本'),finish_reason='stop')],usage=USE)).encode()
        result=self.request(b'')
        self.assertEqual(result['answer'],'文本')
        self.assertEqual(result['amount'],336186)

    def test_replay_after_interruption(self):
        self.request(b'')
        with self.assertRaises(ValueError):
            self.g.send(dict(ticket=self.quote['ticket'],confirm=True),self.record)
        self.conn.request.assert_called_once()

    def test_partial_length_charged_once(self):
        result=self.request(pieces('部分正文','length'))
        self.assertEqual(result['answer'],'部分正文')
        self.assertEqual(result['status'],'Truncated')
        self.assertEqual(self.g.status()['spent']['day'],336186)

    def test_single_override_and_budget(self):
        q=self.prepare(limit=32768)
        self.assertEqual(q['body']['max_tokens'],32768)
        self.assertEqual(self.g.status()['limit'],16384)
        self.assertGreater(q['amount'],880000)
        self.g.configure(dict(storage='session',key=KEY,enabled=True,auto=True,fallback=True,
                              limit=16384,daily='0.50',monthly='30'))
        q=self.prepare(limit=32768)
        self.assertFalse(q['allowed'])
        with self.assertRaises(ValueError):
            self.g.send(dict(ticket=q['ticket'],confirm=True),self.record)
        self.conn.request.assert_not_called()

    def test_unauthorized_is_not_thinking(self):
        self.response.status=401
        result=self.request(b'')
        self.assertEqual(result['amount'],0)
        self.assertNotIn('thinking',str(self.events))
        self.assertIn('401',result['warning'])
