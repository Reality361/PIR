"""External integration check, development only. pip install mcp==1.29.0"""
import asyncio,sys,os,json,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'PIR'))
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
import access
from vault import Vault

async def main():
    with tempfile.TemporaryDirectory() as d:
        v=Vault(Path(d)/'中文 项目'/'pir.sqlite3')
        k=v.save(dict(kind='doc',project='alpha',title='演示',body='临时资料 apple'))
        private=v.save(dict(kind='doc',project='alpha',title='L3',body='apple secret',privacy=3))
        other=v.save(dict(kind='doc',project='beta',title='机密',body='secret apple'))
        v.save(dict(kind='memory',project='alpha',title='个人',body='secret apple'))
        grant=access.issue(v,dict(label='sdk',project='alpha',scope='doc',expires='2099-12-31'))
        cfg=json.loads(grant['config']['standard'])['mcpServers'][grant['name']]
        params=StdioServerParameters(**cfg)
        async with stdio_client(params) as (rd,wr):
            async with ClientSession(rd,wr) as c:
                hello=await c.initialize()
                tools=await c.list_tools()
                print('SDK',hello.protocolVersion,[x.name for x in tools.tools])
                assert {x.name for x in tools.tools}=={'pir_status','pir_search','pir_read'}
                r=await c.call_tool('pir_search',{'query':'apple'})
                assert not r.isError and k in r.content[0].text and 'secret' not in str(r)
                r=await c.call_tool('pir_read',{'id':k,'rev':1})
                assert not r.isError and '临时资料' in r.content[0].text
                r=await c.call_tool('pir_read',{'id':other,'rev':1})
                assert r.isError and 'secret' not in str(r)
                r=await c.call_tool('pir_read',{'id':private,'rev':1})
                assert r.isError and 'secret' not in str(r)
                access.revoke(v,grant['id'])
                assert (await c.call_tool('pir_status',{})).isError
                print('Search, pagination entry, cross-project rejection and live revocation passed')
        grant=access.issue(v,dict(label='client',project='alpha',scope='both',expires='2099-12-31'))
        cfg=json.loads(grant['config']['standard'])['mcpServers'][grant['name']]
        async with stdio_client(StdioServerParameters(**cfg)) as (rd,wr):
            async with ClientSession(rd,wr) as c:
                await c.initialize()
                await c.list_tools()
                for tool,key in [('pir_recall','limit'),('pir_search','limit'),('pir_context','budget')]:
                    filled=await c.call_tool(tool,{'query':'apple',key:None})
                    default=await c.call_tool(tool,{'query':'apple'})
                    assert not filled.isError and filled.content==default.content
                    assert json.loads(filled.content[0].text)['hits']
                assert not (await c.call_tool('pir_read',dict(id=k,rev=1,offset=None))).isError
                print('MCP SDK optional fields OK')
asyncio.run(main())
