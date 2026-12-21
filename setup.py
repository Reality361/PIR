"""PIR 0.4.2 installer. Only touches files listed in the embedded manifest."""
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import contextlib

TARGET=Path(r'D:\PIR')
BUNDLE=Path(__file__).resolve().parent
# GENERATED
BASES=[{'.gitignore': 'c16fdbf49d865de1f2d07b3d87c53bee9ed6e432e50461055889034032bcaf25',
  'Model.cmd': '5d6607a689993b65846ad1f9fba6d00ee13da4019d37a3c2c63fe18ec8630332',
  'PLAN.md': 'ccdf8fc5f0d7452ab0a422f2ab0d043394f4ef85cf4c6ae00a0fd979767e2501',
  'README.md': '2457f491eaa5a5aca0f6df6a638ceefd42220eb39040506450aba9d39cb43f6d',
  'Run.cmd': '387401f5c74671a9e302cda8c4e6c0bef3390a2b7a70934479e95e64b6feac8d',
  'Start.cmd': '8c59203aab56efe4eecc49bbaf336305a9d26400148ad41b09c949014081a28e',
  'Test.cmd': '78a327e08c6de657ec90d0b14355bf7c872259b3f23d626f9dda935ccf29d187',
  'app.py': '2b152dde4e7225fa72155494e9868eca11172ee4931ce37c2cf71c4e6327d768',
  'evaluate_router.py': '63c26563fb9a0c81108ea9a6f9ed5f82091a2d7f86be964dbcec832aa3a9d319',
  'examples/复盘示例.md': 'd5d7d924e0dc2df2e19463631b313c1e30c34a4a4269e146a1a2561b81536efe',
  'model_service.py': '8dc75b9354fecf74e80eba4ebb466722182d1c0c4174523111c74dbbe518f4bf',
  'router.py': '2b3faca82736a4275f30c8647b66b14a5cf646f8d3fe4f88552828fa0d914c33',
  'test_pir.py': '6db145328d9cf90a52e1cf52056a790cb185f416c5e0f48b81402ba2305a1d3d',
  'vault.py': '792cc412e09890892d99182784968fb08d21c2a4177239e3be5ad45b98da2273',
  'web/app.js': '01a14b0e19805604440708389da20f37a0293476971e5b63dbbec3774810822d',
  'web/index.html': '6f93e29bc454ecd91ccae2752b0168028cd5569dacfa3f02d76c473501fac55b',
  'web/style.css': '9d1bf90268164f1496ee46439d8dccb0c763540a2d0a44cc3e473cfa50034e55',
  '先读我.txt': '0b232f9d6dac36bedd1b1f81c3a1ea2d6978a62a2cb265ef2b3223141c608f01'},
 {'.gitignore': '9e08061e44c472ec13fa741ddc5acec9dfbd9329e36b095a42e46112c77f9f75',
  'Benchmark.cmd': '30665472e41724b8904f914f919bc9befd38c0c9c5c0c41429921a59f4c1540d',
  'CheckVectors.cmd': 'c279a1878d328bc6c135edf1f8316326375425329ad27fe09b330aec24a37468',
  'Model.cmd': '5d6607a689993b65846ad1f9fba6d00ee13da4019d37a3c2c63fe18ec8630332',
  'PLAN.md': '64fbc3879d2540f8506527d2627849f491fb07ee43864ed64fb9ec58e3b300ae',
  'README.md': 'c93aa1902aa3e62aa9a2d1a858334d6d7aaa6c615eb7b9efad163f0db93bdee3',
  'Run.cmd': 'b76f22039f35e64702c6758de796575e736051fcdb28956383bf5e59b6b92d61',
  'Semantic.cmd': 'afd9bfa4a730a9362174699e0b4c8d186c95a9afba442f037dce96fb78c7f905',
  'Start.cmd': '8c59203aab56efe4eecc49bbaf336305a9d26400148ad41b09c949014081a28e',
  'Test.cmd': '78a327e08c6de657ec90d0b14355bf7c872259b3f23d626f9dda935ccf29d187',
  'app.py': '71580bcba9b3ab5ac64d89de8610825c71d3bb74840796c9dea1b826b155c327',
  'benchmark.py': '57583fccd4e4747a03ffc565b96b4e5aea3653f777862f1835a7d879963dc40c',
  'check30.json': 'd81412010d0e280ae3808715c453d1c1403ec06693dd6da3d348882d0972d73c',
  'evaluate_router.py': '685a776daa785ea2901b2bef48d3ee5566ea7fa87774c9310d5457d06ca897e1',
  'examples/复盘示例.md': 'd5d7d924e0dc2df2e19463631b313c1e30c34a4a4269e146a1a2561b81536efe',
  'model_service.py': '21eb2eb2755a48fcecc5124f73034843d4a474cd6ac8f9ccc4927794465e38ad',
  'paraphrase.json': '6e56821f27ba72da747e261947d62169be324743350c8b353e5a67f3c5815318',
  'policy.py': '65de707272db85eec98cdcb3cbdeecdd006f733c3e4014f46d246ea6e900ab16',
  'probe.json': 'f8fb6e7bf529472570070107872eef2a74424eed8a950736c3b60589d2d9a6e6',
  'regression50.json': '41d70e71d58e01902f60e5c0b7e3fd8ff89a9c37c86ad299d75931a62820002b',
  'retrieval.py': '902a47b79a3c8a89de7ec22223dbf897dcebbf0e3fd4e1cc7e3d02b402451377',
  'router.py': '6b8fe4e035ac7ded014188507637463491824d4d072e5985589ddfb94443d6ec',
  'semantic.py': 'a85a6c2cf8ae8ed68f1a286370104f4eac1d275aa5cc46f72a0de001a5fb25e1',
  'test_pir.py': '666f50c111fcd79840bab1fd7e3cc88813529acb8eb9663cca1975a3b40f9426',
  'test_v2.py': '63c91c4e894919f65219568101aa9a2c58a8dbd118f7821dd84d05aadab2f46a',
  'vault.py': 'a1e301ea43afa9c28cd97ac1209ccb0dd185434fefd59c3cade6d2ceb3ec9603',
  'web/app.js': '33571c5e9689bc7df656449e10256471617490ec373ba7690582f79bd63b5c78',
  'web/index.html': 'f4faca30bac8353311b52b2c1cd2494b24aa46f884779a1bdbbea32e8a579103',
  'web/style.css': '7655ecc9690f8be4e186a5e56f595123c4da3f2f78a563d2e67c21b8b7f9cd16',
  '先读我.txt': '914d08d4626502bf4ac28dd8050b0b23f944417c67aaef37cab63c66cc5b4388'},
 {'.gitignore': '9e08061e44c472ec13fa741ddc5acec9dfbd9329e36b095a42e46112c77f9f75',
  'Benchmark.cmd': '30665472e41724b8904f914f919bc9befd38c0c9c5c0c41429921a59f4c1540d',
  'CheckVectors.cmd': 'c279a1878d328bc6c135edf1f8316326375425329ad27fe09b330aec24a37468',
  'MCP.md': '770c0dd555f53587ddd69684cab5393f177c130e9991fb733b3195dc046c875d',
  'Model.cmd': '5d6607a689993b65846ad1f9fba6d00ee13da4019d37a3c2c63fe18ec8630332',
  'PLAN.md': '961556c5be4d6a9fa472bab827652b28127819c21c3209382f6cabf892edcb36',
  'README.md': 'f399eaf601ad427a21d2991fe6779db9845138182254a67daf63958b24f4af67',
  'Run.cmd': 'b76f22039f35e64702c6758de796575e736051fcdb28956383bf5e59b6b92d61',
  'Semantic.cmd': 'afd9bfa4a730a9362174699e0b4c8d186c95a9afba442f037dce96fb78c7f905',
  'Start.cmd': '8c59203aab56efe4eecc49bbaf336305a9d26400148ad41b09c949014081a28e',
  'Test.cmd': '78a327e08c6de657ec90d0b14355bf7c872259b3f23d626f9dda935ccf29d187',
  'access.py': '892ab8f8fd141c3ece585bfc84e96716c7ec669b6428408b9432e5072dfae313',
  'app.py': 'd2b060dbefb6230ad862742c0b69f756fa18ee239ea8ff6202b30a0d6b87d92e',
  'benchmark.py': '2c13b1018bed2ca48efb97db4f64c0fe69783490e314d5f4815379f600193141',
  'check30.json': 'd81412010d0e280ae3808715c453d1c1403ec06693dd6da3d348882d0972d73c',
  'evaluate_router.py': '4f6330e8b44c6066a311a3c72aaf4db24e78a90844a66fdf4e3c2b866933e190',
  'examples/复盘示例.md': 'd5d7d924e0dc2df2e19463631b313c1e30c34a4a4269e146a1a2561b81536efe',
  'mcp_bridge.py': 'e586551409a29cbaf78315562350961b318d7ca73a1b8ea114e64b182f70a632',
  'memories.py': '15f4ead97c8d130db6373b3b528c4bbdb5603db7590244224b0d1ea1cae11050',
  'model_service.py': '21eb2eb2755a48fcecc5124f73034843d4a474cd6ac8f9ccc4927794465e38ad',
  'paraphrase.json': '6e56821f27ba72da747e261947d62169be324743350c8b353e5a67f3c5815318',
  'policy.py': '65de707272db85eec98cdcb3cbdeecdd006f733c3e4014f46d246ea6e900ab16',
  'probe.json': 'f8fb6e7bf529472570070107872eef2a74424eed8a950736c3b60589d2d9a6e6',
  'regression50.json': '41d70e71d58e01902f60e5c0b7e3fd8ff89a9c37c86ad299d75931a62820002b',
  'retrieval.py': '87e43a0c6964db8447f261d467838a58f202fdafa0e82c3e6a207408328b7140',
  'router.py': '7d3a4d0775f899291c4e286dcccb4e156d4c2e0568e618d5297d26194313da2d',
  'semantic.py': '1e90f60b1d3ac85e3213f8741f6792c14a68b7a1e81a2eaf4d217c0ff798380e',
  'test_pir.py': '666f50c111fcd79840bab1fd7e3cc88813529acb8eb9663cca1975a3b40f9426',
  'test_v2.py': '63c91c4e894919f65219568101aa9a2c58a8dbd118f7821dd84d05aadab2f46a',
  'test_v3.py': 'e99199c5d0b104ce58f4de93a01fb5324ac9ff386948875b24dddadbb91f51ee',
  'vault.py': 'b9f17dff1e9a60e7ba2e93a56e9499e7935607c3ffd7c6cf9d2abdecbc79d2a0',
  'web/app.js': '6c45d2151ab768b2b7adee26704c30d575f6bc2eb328dd41e39a765f38d5a8d3',
  'web/index.html': '81d9a81f6ef1365c186da585ef4437998b84bce93f21221a8fabe82fc98a0fa0',
  'web/style.css': 'a8a91808632509e48e16897c3e48b24ac57749da81fb7cde92d45e9ee6b2bf92',
  '先读我.txt': 'dfd1b5cfe1ff5bb6a3b3e0e4cfd6794c26121bb869533aba465edc1af733a6a8'},
 {'.gitignore': '9e08061e44c472ec13fa741ddc5acec9dfbd9329e36b095a42e46112c77f9f75',
  'Benchmark.cmd': '30665472e41724b8904f914f919bc9befd38c0c9c5c0c41429921a59f4c1540d',
  'CLOUD.md': '07126fa7ad514a00fdf6919c0b0588b8dc836379f3f952caadee1bbaa571db15',
  'CheckVectors.cmd': 'c279a1878d328bc6c135edf1f8316326375425329ad27fe09b330aec24a37468',
  'MCP.md': 'e8dc56279d56c0a89cc7fa924a1ac52a1411118405978ca77b59ead1464881fa',
  'Model.cmd': '5d6607a689993b65846ad1f9fba6d00ee13da4019d37a3c2c63fe18ec8630332',
  'PLAN.md': '75e9bfd7b828ef56e40b177f4f719ef19e3e49ce7b4aae99c9ad8d35bdfcae88',
  'README.md': 'a7840dfdf827b62193f5413bfff89bf4dd1cfa94de0ef3cad3d4b86c5c9f88da',
  'Run.cmd': 'b76f22039f35e64702c6758de796575e736051fcdb28956383bf5e59b6b92d61',
  'Semantic.cmd': 'afd9bfa4a730a9362174699e0b4c8d186c95a9afba442f037dce96fb78c7f905',
  'Start.cmd': '8c59203aab56efe4eecc49bbaf336305a9d26400148ad41b09c949014081a28e',
  'Test.cmd': '78a327e08c6de657ec90d0b14355bf7c872259b3f23d626f9dda935ccf29d187',
  'access.py': '892ab8f8fd141c3ece585bfc84e96716c7ec669b6428408b9432e5072dfae313',
  'app.py': 'ada8994d20fb556d6f9bb528856e273404c0a1ef3157633e48f6a78e79c44284',
  'benchmark.py': 'c8b52814d4a34b93b7159899a680df7caa219e9af428ea8122f8a806d205484c',
  'check30.json': 'd81412010d0e280ae3808715c453d1c1403ec06693dd6da3d348882d0972d73c',
  'cloud.py': '0b058d2d14b0fd69c420cb323d9d10a044ac8e61c95b9109eff7ed77cda02520',
  'deepseek.py': 'df531caebbffe762c8d0be96ac740452e830d43ac673c853c7105a5ba5a34fac',
  'engine24.json': '198e752ebf370bd344e0a1a85b20c881111ac2898b6b0617db35e72496c1d66b',
  'evaluate_router.py': '29061b35e6f77411ddd085e1ddabff250ee7449d7d6ce8e86bd9f33c1bf80cc1',
  'examples/复盘示例.md': 'd5d7d924e0dc2df2e19463631b313c1e30c34a4a4269e146a1a2561b81536efe',
  'keyring_win.py': '47f776d43eea53517629d3e0055f1b19927e039eb7717e03bacca6a70418efd3',
  'mcp_bridge.py': 'f0509b052606e865ad37ba005492ac2b2866033a80568adadf30ab49e1cd751e',
  'memories.py': 'ba5f731e51d2159027066766d1fdaff240fdf21bcd309536c871733452a9a548',
  'model_service.py': '21eb2eb2755a48fcecc5124f73034843d4a474cd6ac8f9ccc4927794465e38ad',
  'paraphrase.json': '6e56821f27ba72da747e261947d62169be324743350c8b353e5a67f3c5815318',
  'policy.py': '65de707272db85eec98cdcb3cbdeecdd006f733c3e4014f46d246ea6e900ab16',
  'probe.json': 'f8fb6e7bf529472570070107872eef2a74424eed8a950736c3b60589d2d9a6e6',
  'regression50.json': '41d70e71d58e01902f60e5c0b7e3fd8ff89a9c37c86ad299d75931a62820002b',
  'retrieval.py': '87e43a0c6964db8447f261d467838a58f202fdafa0e82c3e6a207408328b7140',
  'router.py': '45fe1e760565850826c3774c0b617c20879f43e45df7bfd2f02d2858b525b619',
  'semantic.py': '1e90f60b1d3ac85e3213f8741f6792c14a68b7a1e81a2eaf4d217c0ff798380e',
  'test_pir.py': '666f50c111fcd79840bab1fd7e3cc88813529acb8eb9663cca1975a3b40f9426',
  'test_v2.py': '63c91c4e894919f65219568101aa9a2c58a8dbd118f7821dd84d05aadab2f46a',
  'test_v3.py': 'e99199c5d0b104ce58f4de93a01fb5324ac9ff386948875b24dddadbb91f51ee',
  'test_v4.py': 'bd87e9b529295b18fd93fbd0056bb5f0964f539ecbb38c920c9ed7ad61bbfad6',
  'vault.py': '96ca6877a19c571496741e369ad9b1902363773170ba5effd01b3429c161c5c8',
  'web/app.js': '64ed9bce679b3435211cfd35b77cc80d11b5b9ad75f74a5763e5ae9079b93180',
  'web/index.html': '590a950fd831af4895112a93d4fbbf37c24acdd221d018a9bc9493db6b00b3bf',
  'web/style.css': 'fcad4e03c2b186f29424f55d91f8943e79a7252d7ef77129f9aaf2e8eee1cc28',
  '先读我.txt': 'a665e0f29ce8b7fe8a4bc55cde4c45601d8a405e8e2689a4249fe9342b1728cb'},
 {'.gitignore': '9e08061e44c472ec13fa741ddc5acec9dfbd9329e36b095a42e46112c77f9f75',
  'Benchmark.cmd': '30665472e41724b8904f914f919bc9befd38c0c9c5c0c41429921a59f4c1540d',
  'CLOUD.md': 'e4c77c80b1fea3245ae594117686331dbf6219156edc7b72aa2c7fcc3ad2e38e',
  'CheckVectors.cmd': 'c279a1878d328bc6c135edf1f8316326375425329ad27fe09b330aec24a37468',
  'MCP.md': 'e8dc56279d56c0a89cc7fa924a1ac52a1411118405978ca77b59ead1464881fa',
  'Model.cmd': '5d6607a689993b65846ad1f9fba6d00ee13da4019d37a3c2c63fe18ec8630332',
  'PLAN.md': 'fc2236f82d87f5ae6b9cb8dc908805ab73a19760589923eb44bc1d9766352cde',
  'README.md': '4b771a45919c51bc5fc41c8f54ce362c9f7dd03c66fbe97197e8c21942410676',
  'Run.cmd': 'b76f22039f35e64702c6758de796575e736051fcdb28956383bf5e59b6b92d61',
  'Semantic.cmd': 'afd9bfa4a730a9362174699e0b4c8d186c95a9afba442f037dce96fb78c7f905',
  'Start.cmd': '8c59203aab56efe4eecc49bbaf336305a9d26400148ad41b09c949014081a28e',
  'Test.cmd': '78a327e08c6de657ec90d0b14355bf7c872259b3f23d626f9dda935ccf29d187',
  'access.py': '892ab8f8fd141c3ece585bfc84e96716c7ec669b6428408b9432e5072dfae313',
  'app.py': '4c422b56b981527b19467afd7aef5fcf51ce86185fe746b14a60ec4e1494684c',
  'benchmark.py': '682fa39cf743c9e8f57ae94eba100aa7650057ab08c721284e2873a1e6a10371',
  'check30.json': 'd81412010d0e280ae3808715c453d1c1403ec06693dd6da3d348882d0972d73c',
  'cloud.py': 'b5ce5c3381a813f354307c67bfb277f4ee32b49ef68afb07af01f238964474f7',
  'deepseek.py': '0cc0c4fcdd7cd96db8e6f21038a38ed351dedc43af64226e9381d235f70bdfd2',
  'engine24.json': '198e752ebf370bd344e0a1a85b20c881111ac2898b6b0617db35e72496c1d66b',
  'evaluate_router.py': '29061b35e6f77411ddd085e1ddabff250ee7449d7d6ce8e86bd9f33c1bf80cc1',
  'examples/复盘示例.md': 'd5d7d924e0dc2df2e19463631b313c1e30c34a4a4269e146a1a2561b81536efe',
  'keyring_win.py': '47f776d43eea53517629d3e0055f1b19927e039eb7717e03bacca6a70418efd3',
  'mcp_bridge.py': 'e9b133daa000dbae9ff0bf7468808b719fd6d738d60a819cd18c0de30d1944ba',
  'memories.py': 'ba5f731e51d2159027066766d1fdaff240fdf21bcd309536c871733452a9a548',
  'model_service.py': '21eb2eb2755a48fcecc5124f73034843d4a474cd6ac8f9ccc4927794465e38ad',
  'paraphrase.json': '6e56821f27ba72da747e261947d62169be324743350c8b353e5a67f3c5815318',
  'policy.py': '65de707272db85eec98cdcb3cbdeecdd006f733c3e4014f46d246ea6e900ab16',
  'probe.json': 'f8fb6e7bf529472570070107872eef2a74424eed8a950736c3b60589d2d9a6e6',
  'regression50.json': '41d70e71d58e01902f60e5c0b7e3fd8ff89a9c37c86ad299d75931a62820002b',
  'retrieval.py': '87e43a0c6964db8447f261d467838a58f202fdafa0e82c3e6a207408328b7140',
  'router.py': '45fe1e760565850826c3774c0b617c20879f43e45df7bfd2f02d2858b525b619',
  'semantic.py': '1e90f60b1d3ac85e3213f8741f6792c14a68b7a1e81a2eaf4d217c0ff798380e',
  'test_pir.py': '666f50c111fcd79840bab1fd7e3cc88813529acb8eb9663cca1975a3b40f9426',
  'test_v2.py': '63c91c4e894919f65219568101aa9a2c58a8dbd118f7821dd84d05aadab2f46a',
  'test_v3.py': 'e99199c5d0b104ce58f4de93a01fb5324ac9ff386948875b24dddadbb91f51ee',
  'test_v4.py': '42f39c607959b68bed0e481b7870010ae017698c2849a1e1fbb847424a56f5e0',
  'vault.py': '912ed2140cd78131e956171219b1300990c46969b7a00227251cc68ca34ad4df',
  'web/app.js': 'c51fb20e227ba858cce607644e4167ca9e124ff25ad70ba2496265aadf31f690',
  'web/index.html': '061afc7c2020f8e6024d16663ce15f9f4cfa4159cf3bbe9e9ffc5575c6ce50ef',
  'web/style.css': 'fcad4e03c2b186f29424f55d91f8943e79a7252d7ef77129f9aaf2e8eee1cc28',
  '先读我.txt': '6105a925ddf2d229b20b4434387aa37e1bd7cca7a55f2d8b64adf953bc2a6281'}]
NEW={'.gitignore': '9e08061e44c472ec13fa741ddc5acec9dfbd9329e36b095a42e46112c77f9f75',
 'Benchmark.cmd': '30665472e41724b8904f914f919bc9befd38c0c9c5c0c41429921a59f4c1540d',
 'CLOUD.md': 'a82be087f33b99bb6d8a906f1fc254c78387b2895861ee95c9ff4f98074f112f',
 'CheckVectors.cmd': 'c279a1878d328bc6c135edf1f8316326375425329ad27fe09b330aec24a37468',
 'MCP.md': 'e8dc56279d56c0a89cc7fa924a1ac52a1411118405978ca77b59ead1464881fa',
 'Model.cmd': '5d6607a689993b65846ad1f9fba6d00ee13da4019d37a3c2c63fe18ec8630332',
 'PLAN.md': '67dd28562fa89c1fa10225cdbc9ae1f7924370a37b033e95a451a6ae59dbf5ac',
 'README.md': 'a118ccf31d2bd2e9123865f5a6a0e623852fb461103eaabd2d24c204a707ca2b',
 'Run.cmd': 'b76f22039f35e64702c6758de796575e736051fcdb28956383bf5e59b6b92d61',
 'Semantic.cmd': 'afd9bfa4a730a9362174699e0b4c8d186c95a9afba442f037dce96fb78c7f905',
 'Start.cmd': '8c59203aab56efe4eecc49bbaf336305a9d26400148ad41b09c949014081a28e',
 'THIRD_PARTY.txt': '6297c19f89edc9fb02a635eae8f69297129c168b3c390557af5d1e4c81d8c4cd',
 'Test.cmd': '78a327e08c6de657ec90d0b14355bf7c872259b3f23d626f9dda935ccf29d187',
 'access.py': '892ab8f8fd141c3ece585bfc84e96716c7ec669b6428408b9432e5072dfae313',
 'app.py': 'ef750d61655eadd1c9cd7f5dc8fbde0532a004cf43a6d9591c17e6db7b9a0819',
 'benchmark.py': 'e973af6f025a7bd717a50ea479d2925e06d09ffc97ff32b29a70d8c82f830e14',
 'check30.json': 'd81412010d0e280ae3808715c453d1c1403ec06693dd6da3d348882d0972d73c',
 'cloud.py': '93a41ebfb09724733151536fe52cff334860d39fca8162d70ba6dc1e677ed393',
 'deepseek.py': 'ceac8c2f8b082c20fb1abb08fc1e46cd49537ec0f86114b0abecc7b613f34538',
 'engine24.json': '198e752ebf370bd344e0a1a85b20c881111ac2898b6b0617db35e72496c1d66b',
 'evaluate_router.py': '29061b35e6f77411ddd085e1ddabff250ee7449d7d6ce8e86bd9f33c1bf80cc1',
 'examples/复盘示例.md': 'd5d7d924e0dc2df2e19463631b313c1e30c34a4a4269e146a1a2561b81536efe',
 'keyring_win.py': '47f776d43eea53517629d3e0055f1b19927e039eb7717e03bacca6a70418efd3',
 'mcp_bridge.py': '714322680218509f907b93638a15e5ff4a370539b8cf61aa58c13e24c31082ac',
 'memories.py': 'ba5f731e51d2159027066766d1fdaff240fdf21bcd309536c871733452a9a548',
 'model_service.py': '21eb2eb2755a48fcecc5124f73034843d4a474cd6ac8f9ccc4927794465e38ad',
 'paraphrase.json': '6e56821f27ba72da747e261947d62169be324743350c8b353e5a67f3c5815318',
 'policy.py': '65de707272db85eec98cdcb3cbdeecdd006f733c3e4014f46d246ea6e900ab16',
 'probe.json': 'f8fb6e7bf529472570070107872eef2a74424eed8a950736c3b60589d2d9a6e6',
 'regression50.json': '41d70e71d58e01902f60e5c0b7e3fd8ff89a9c37c86ad299d75931a62820002b',
 'retrieval.py': '87e43a0c6964db8447f261d467838a58f202fdafa0e82c3e6a207408328b7140',
 'router.py': '45fe1e760565850826c3774c0b617c20879f43e45df7bfd2f02d2858b525b619',
 'semantic.py': '1e90f60b1d3ac85e3213f8741f6792c14a68b7a1e81a2eaf4d217c0ff798380e',
 'test_live.py': '5bf470b5ecacc90d65b3bb37803f1b47244f9bcf822da9c6fa8bf054fb762d7d',
 'test_pir.py': '666f50c111fcd79840bab1fd7e3cc88813529acb8eb9663cca1975a3b40f9426',
 'test_v2.py': '63c91c4e894919f65219568101aa9a2c58a8dbd118f7821dd84d05aadab2f46a',
 'test_v3.py': 'e99199c5d0b104ce58f4de93a01fb5324ac9ff386948875b24dddadbb91f51ee',
 'test_v4.py': '42f39c607959b68bed0e481b7870010ae017698c2849a1e1fbb847424a56f5e0',
 'vault.py': '912ed2140cd78131e956171219b1300990c46969b7a00227251cc68ca34ad4df',
 'web/app.js': 'bfb9519653bbcac1c4860cac2717d65fa2e4b3adeff43588222b1cf752d5f28a',
 'web/code.min.css': '9f208d022102b1d0c7aebfecd8e42ca7997d5de636649d2b31ea63093d809019',
 'web/fonts/KaTeX_AMS-Regular.woff2': '0cdd387c9590a1a9f9794560022dbb59654a7d86f187aa0c81495ad42d3a7308',
 'web/fonts/KaTeX_Caligraphic-Bold.woff2': 'de7701e42cf1f4cf0b766c03fb27977207eee2f4fd5d76fa82188406da43ea4c',
 'web/fonts/KaTeX_Caligraphic-Regular.woff2': '5d53e70ad607c2352162dec9e0923fb54ecdafaccbf604cd8dcf7d00facb989b',
 'web/fonts/KaTeX_Fraktur-Bold.woff2': '74444efd593c005e3f4573b44524704c0af0a937fe911cca9e94068d0d140d3f',
 'web/fonts/KaTeX_Fraktur-Regular.woff2': '51814d270d06ff0255dba0799994fa4d8c84d11f09951d47595f4abb1f3602dc',
 'web/fonts/KaTeX_Main-Bold.woff2': '379fd3f02949cf1e58b3a50a09c3279a368a28033514db14373e6a25f975614c',
 'web/fonts/KaTeX_Main-BoldItalic.woff2': '99cd42a3c072d918f2f44984a807cf7aa16e13545fd0875fc07c6c65f99e715b',
 'web/fonts/KaTeX_Main-Italic.woff2': '97479ca6cce906abc961ecac96faa5f9ca2e61b8e7670d475826bcdee9a7c267',
 'web/fonts/KaTeX_Main-Regular.woff2': 'c2342cd8b869e01752a9321dc17213fc40d4d04c79688c1d43f2cf316abd7866',
 'web/fonts/KaTeX_Math-BoldItalic.woff2': '6407536dc12b676e5b3f4cf96b101c266b01c5accc78534f07b4df34bd8a0e88',
 'web/fonts/KaTeX_Math-Italic.woff2': '7bcfc32ee82a4339ab0cc3d016819ca9e553cc75c82e9f1090c264650b3fc6a8',
 'web/fonts/KaTeX_SansSerif-Bold.woff2': 'e99ae51144bf1232efcc1bfe5add36262c6866b0faab24fa75740e1b98577a62',
 'web/fonts/KaTeX_SansSerif-Italic.woff2': '00b26ac825e2095056396e0553b8ac26d3f8ad158c3826e28b4c45b385c4714a',
 'web/fonts/KaTeX_SansSerif-Regular.woff2': '68e8c73ef42afd3ccec58bf0fba302cce448938e7fc020a5e31f8a952eee1342',
 'web/fonts/KaTeX_Script-Regular.woff2': '036d4e95149b69ff9bcc0cd55771efeb25ffa3947293e69acd78d5ac328c684b',
 'web/fonts/KaTeX_Size1-Regular.woff2': '6b47c40166b6dbe21a5dfca7718413f2147fd2399be1ba605d8ad39cedf25dfe',
 'web/fonts/KaTeX_Size2-Regular.woff2': 'd04c54219f9eaec6d4d4fd42dfb28785975a4794d6b2fc71e566b9cd6db842dd',
 'web/fonts/KaTeX_Size3-Regular.woff2': '73d591271b1604960cb10bb90fee021670af7297017e0e98480b332d11f51995',
 'web/fonts/KaTeX_Size4-Regular.woff2': 'a4af7d414440a1c1790825cfb700cf9cf43b0f2c4b04f0ebc523011ad9853ec0',
 'web/fonts/KaTeX_Typewriter-Regular.woff2': '71d517d67827787cfabdf186914cc3358eda539e37931941f2b2fd4a21f68c0b',
 'web/highlight.min.js': '06304a5de1d3fa5b5d4029e6036b083d061e9f023f27e1ee9cc03a504fa92aba',
 'web/index.html': 'de22116350cd4707d2acaba138414988e516184df24f67d03755df4012f3b884',
 'web/katex.min.css': '00e0b094171b07f58422075f469b4feac2b2f7bce1aeec943c08da4d697f4dcf',
 'web/katex.min.js': 'fa140498b8cfc8302cbe5e7cb1bdbc1f952bc38b3fa258ede09e73edbf9a74bc',
 'web/markdown-it.min.js': '477bf88cf6f75fe1d90c7e9f64e6494b4bb5f61c8502a13ac85257ec803f2d1c',
 'web/render.js': '0ce0790a3a11a01cce8fc56a97f60273e83744178d38bed3b33803cfcee44cdc',
 'web/style.css': '1387db27c5d171c12c19f597e27aa8f792bf9a0040f963f0c2ad9a4ac8934e1a',
 '先读我.txt': '7dac114e38b42625f6e99a14a498f22f1dfe0bae752dba18a25c219c407fd3e8'}
# END GENERATED


def digest(raw):
    return hashlib.sha256(raw.replace(b'\r\n',b'\n')).hexdigest()


def plain(path):
    info=path.lstat()
    if path.is_symlink() or getattr(info,'st_file_attributes',0)&0x400:
        raise RuntimeError('路径存在重定向，未写入。'+str(path))


def read(path):
    if not os.path.lexists(path):
        return None
    plain(path)
    if not path.is_file() or path.stat().st_size>4_000_000:
        raise RuntimeError('文件异常。'+str(path))
    return path.read_bytes()


def commit(path,value):
    if value is None:
        path.unlink()
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix='.pir-',dir=path.parent,delete=False) as f:
        stage=Path(f.name)
    try:
        with stage.open('wb') as f:
            f.write(value)
            f.flush()
            os.fsync(f.fileno())
        os.replace(stage,path)
    finally:
        stage.unlink(missing_ok=True)


def transaction(root,before,after,check):
    changed=[]
    try:
        for name,value in after.items():
            path=root/name
            if read(path)!=before[name]:
                raise RuntimeError('升级时发现文件已被改动。'+name)
            if before[name]!=value:
                commit(path,value)
                changed.append(name)
        check()
    except BaseException:
        errors=[]
        for name in reversed(changed):
            try:
                if read(root/name)!=after[name]:
                    raise RuntimeError(name)
                commit(root/name,before[name])
            except Exception:
                errors.append(name)
        if errors:
            raise RuntimeError('部分文件需要从备份手动复原。'+str(errors))
        print('已撤回此次程序文件改动。')
        raise


def check_dirs(root):
    if root.resolve()==(BUNDLE/'PIR').resolve():
        raise RuntimeError('请将安装包完整解压到其他目录，例如 D:\\PIR-Setup，再运行。')
    for folder in [root,root/'data',root/'web',root/'web'/'fonts',root/'examples',root/'temp']:
        if os.path.lexists(folder):
            plain(folder)
            if not folder.is_dir():
                raise RuntimeError('不是目录。'+str(folder))


def backup_db(root,folder):
    file=root/'data'/'pir.sqlite3'
    if not os.path.lexists(file):
        return
    plain(file)
    with contextlib.closing(sqlite3.connect(file.resolve().as_uri()+'?mode=ro',uri=True)) as old:
        if old.execute('PRAGMA user_version').fetchone()[0]!=1:
            raise RuntimeError('数据库版本不兼容，升级停止。')
        with contextlib.closing(sqlite3.connect(folder/'pir.sqlite3')) as new:
            old.backup(new)
            if new.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
                raise RuntimeError('数据库备份检查失败。')


# R2: the 95-test development suite is available separately. Installation still
# checks all file digests plus critical functional tests on the installed copy.
SMOKE = [
    'test_pir.Cases.test_five_auto_routes',
    'test_pir.Cases.test_ask_reads_only_project_and_has_evidence',
    'test_pir.Cases.test_restore_atomic',
    'test_v2.Tests.test_legacy',
    'test_v3.TestV3.test_auto',
    'test_v3.TestV3.test_resolution',
    'test_v4.GatewayTests.test_off_by_default',
    'test_v4.GatewayTests.test_export_mcp_and_candidates',
    'test_v4.GatewayTests.test_zero_budgets',
    'test_v4.GatewayTests.test_record_revoked',
    'test_v4.GatewayTests.test_body_and_accounting',
    'test_live.TestLive.test_phases_and_usage',
    'test_live.TestLive.test_local_event_precedes_fallback',
    'test_pir.Cases.test_hardened_api'
]
# Isolated interpreter. The runner uses only temporary vaults and simulated keys.
RUNNER = r"""
import faulthandler,sys,os,time
print('PIR STEP loading test modules',flush=True)
faulthandler.dump_traceback_later(35)
import unittest
sys.path.insert(0,os.getcwd())
spec=sys.argv[1:]
suite=unittest.defaultTestLoader.loadTestsFromNames(spec)
count=suite.countTestCases()
print('PIR STEP loaded',count,flush=True)
class Progress(unittest.TextTestResult):
    def startTest(self,test):
        self.started=time.monotonic()
        faulthandler.dump_traceback_later(35)
        print('PIR STEP [%d/%d] %s'%(self.testsRun+1,count,test.id()),flush=True)
        super().startTest(test)
    def stopTest(self,test):
        faulthandler.cancel_dump_traceback_later()
        print('PIR DONE %.2fs'%(time.monotonic()-self.started),flush=True)
        super().stopTest(test)
r=unittest.TextTestRunner(verbosity=0,resultclass=Progress,failfast=False).run(suite)
faulthandler.cancel_dump_traceback_later()
expected=95 if 'test_pir' in spec else len(spec)
if count!=expected or r.testsRun!=expected or r.skipped or not r.wasSuccessful():
    sys.exit('PIR TEST FAILED')
print('PIR TEST OK %d/%d'%(count,count),flush=True)
"""

def run_checks(root,full=False,*,idle=None,limit=None,runner=RUNNER):
    # Redirect to a regular file: no pipe buffer or inherited pipe EOF dependency.
    idle=idle if idle is not None else (150 if full else 90)
    limit=limit if limit is not None else (1800 if full else 600)
    tests=['test_pir','test_v2','test_v3','test_v4','test_live'] if full else SMOKE
    expected=95 if full else len(SMOKE)
    mode='full' if full else 'install'
    with tempfile.TemporaryDirectory(prefix='.pir-test-',dir=root.parent if full else root) as tmp:
        env=dict(os.environ,TEMP=tmp,TMP=tmp,TMPDIR=tmp)
        args=[sys.executable,'-I','-u','-B','-X','utf8','-c',runner,*tests]
        with tempfile.NamedTemporaryFile(mode='wb',dir=BUNDLE,prefix='PIR-'+mode+'-',suffix='.log',delete=False) as f:
            log=Path(f.name)
            f.write(('PIR 0.4.2 | '+mode+' | Python '+sys.version.split()[0]+'\n').encode())
            f.flush()
        print('离线检查日志',log,flush=True)
        started=last=notice=time.monotonic()
        offset=0
        partial=b''
        stage='启动 Python'
        succeeded=False
        def read_progress():
            nonlocal last,offset,partial,stage,succeeded
            with log.open('rb') as src:
                src.seek(offset)
                block=src.read()
                offset=src.tell()
            lines=(partial+block).split(b'\n')
            partial=lines.pop()
            for raw in lines:
                line=raw.decode('utf8','replace').rstrip()
                if line.startswith('PIR STEP '):
                    last=time.monotonic()
                    stage=line[9:]
                    print('  '+stage,flush=True)
                elif line.startswith('PIR TEST OK '):
                    succeeded=line=='PIR TEST OK %d/%d'%(expected,expected)
                    print(line,flush=True)
                elif line.startswith(('FAIL:','ERROR:','Timeout ')):
                    print(line,flush=True)
        with log.open('ab',buffering=0) as out:
            proc=subprocess.Popen(args,cwd=root,env=env,stdin=subprocess.DEVNULL,
                                  stdout=out,stderr=subprocess.STDOUT)
            timeout=''
            try:
                while proc.poll() is None:
                    read_progress()
                    now=time.monotonic()
                    if now-last>idle or now-started>limit:
                        timeout='单项超时' if now-last>idle else '总时间超限'
                        break
                    if now-notice>10:
                        print(f'  等待 {int(now-last)} 秒 · {stage}',flush=True)
                        notice=now
                    time.sleep(.12)
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                read_progress()
            if timeout:
                out.write((timeout+' · '+stage+'\n').encode('utf8'))
                raise RuntimeError(f'{timeout} · {stage}。详情见 {log}')
        if proc.returncode or not succeeded:
            tail=log.read_bytes().decode('utf8','replace')[-1600:]
            print(tail,flush=True)
            raise RuntimeError('离线检查未通过。详情见 '+str(log))


def verify_files(root):
    for n,h in NEW.items():
        if digest(read(root/n))!=h:
            raise RuntimeError('文件校验失败。'+n)


def verify(root):
    print('检查已安装的程序文件…',flush=True)
    verify_files(root)
    if os.name=='nt':
        print('检查 Run.cmd 启动…',flush=True)
        shell=str(Path(os.environ['SystemRoot'])/'System32'/'cmd.exe')
        check=subprocess.run([shell,'/d','/c','Run.cmd','--help'],cwd=root,stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=30)
        if check.returncode or b'--semantic-service' not in check.stdout:
            raise RuntimeError('Run.cmd 启动检查未通过。')
    print('执行安装必检，完整 95 项可用解压目录中的 Full-Test.cmd 单独运行。',flush=True)
    run_checks(root)
    verify_files(root)


def install(root):
    check_dirs(root)
    payload={}
    for n,h in NEW.items():
        v=read(BUNDLE/'PIR'/n)
        if v is None or digest(v)!=h:
            raise RuntimeError('安装包文件不完整，请重新解压。'+n)
        payload[n]=v
    if not payload:
        raise RuntimeError('安装清单为空。')
    if not root.exists():
        root.mkdir()
    before={n:read(root/n) for n in NEW}
    hashes={n:digest(v) for n,v in before.items() if v is not None}
    if hashes==NEW:
        verify(root)
        print('当前已是 0.4.2。')
        return None
    upgrade=before['app.py'] is not None
    if not upgrade and (any(root.iterdir())):
        raise RuntimeError('目标非空且没有找到 PIR。请保留原文件并检查目录。')
    if upgrade:
        OLD=next((x for x in BASES if x.get('app.py')==hashes.get('app.py')),None)
        if not OLD:
            raise RuntimeError('当前升级器适用于 PIR 0.1.2、0.2.0、0.3.0、0.4.0（含 R2）或 0.4.1 原版。检测到其他版本或更改。')
        for n,h in hashes.items():
            if h!=OLD.get(n):
                raise RuntimeError('遇到同名或本地修改的文件，已保留原文件并停止。'+n)
        for n in OLD:
            if n not in hashes and n.endswith(('.py','.cmd','.js','.css','.html')):
                raise RuntimeError('缺少必要原文件。'+n)
    backup=None
    if upgrade:
        backup=Path(tempfile.mkdtemp(prefix='backup-before-0.4.2-'+time.strftime('%Y%m%d-%H%M%S')+'-',dir=root))
        print('升级前备份目录',backup,flush=True)
        for n,raw in before.items():
            if raw is not None:
                dest=backup/'files'/n
                commit(dest,raw)
                if read(dest)!=raw:
                    raise RuntimeError('原文件备份校验失败。')
        backup_db(root,backup)
        (backup/'saved.json').write_text(json.dumps(hashes),encoding='utf-8')
    print('正在更新程序并运行离线自检…',flush=True)
    transaction(root,before,payload,lambda:verify(root))
    return backup


def rollback(root):
    check_dirs(root)
    candidates=sorted((p for p in root.glob('backup-before-0.4.2-*') if (p/'saved.json').is_file()),
                      key=lambda p:p.stat().st_mtime_ns,reverse=True)
    if not candidates:
        raise RuntimeError('没有可用的升级前程序备份。')
    b=candidates[0]
    plain(b)
    saved=json.loads(read(b/'saved.json'))
    OLD=next((x for x in BASES if x['app.py']==saved.get('app.py')),None)
    if not OLD:raise RuntimeError('无法验证旧版本。')
    data=root/'data'/'pir.sqlite3'
    if data.is_file():
        with contextlib.closing(sqlite3.connect(data.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'pir_access' in tables and db.execute("SELECT 1 FROM pir_access WHERE expires>=date('now','localtime')").fetchone():
                if 'mcp_bridge.py' not in OLD or ('cloud.py' not in OLD and 'pir_privacy' in tables and db.execute('SELECT 1 FROM pir_privacy WHERE level=3').fetchone()):
                    raise RuntimeError('先在工作台撤销尚未到期的客户端授权。旧版没有 L3 保护。')
            if 'mcp_bridge.py' not in OLD and 'pir_span' in tables and db.execute("SELECT 1 FROM pir_span WHERE starts>date('now','localtime') AND voided=0").fetchone():
                raise RuntimeError('旧版可能提前显示未来记忆。请先处理未生效记录，再回退。')
    current={n:read(root/n) for n in NEW}
    prior={}
    for n,h in NEW.items():
        if current[n] is None or digest(current[n])!=h:
            raise RuntimeError('当前版本已变化，停止以保护你的更改。'+n)
        raw=read(b/'files'/n)
        if raw is None:
            if n in saved or (n in OLD and n.endswith(('.cmd','.py','.css','.js','.html'))):
                raise RuntimeError('备份缺失。'+n)
        elif digest(raw)!=OLD.get(n):
            raise RuntimeError('备份内容异常。'+n)
        prior[n]=raw
    def check():
        if any(read(root/k)!=val for k,val in prior.items()):
            raise RuntimeError('回退校验失败。')
    transaction(root,current,prior,check)
    print('已恢复升级前的程序。保留现有数据库与模型。')


def main():
    if os.name!='nt' or sys.version_info<(3,10):
        raise RuntimeError('本安装器需要 Windows 和 Python 3.10 或更新版本。')
    sqlite3.connect(':memory:').execute('CREATE VIRTUAL TABLE t USING fts5(x)')
    if '--full-test' in sys.argv:
        print('在解压目录进行完整离线诊断，不更新现有程序。',flush=True)
        verify_files(BUNDLE/'PIR')
        run_checks(BUNDLE/'PIR',True)
        return
    for port in [17861]:
        with socket.socket() as s:
            s.settimeout(.7)
            if s.connect_ex(('127.0.0.1',port))==0:
                raise RuntimeError(f'端口 {port} 仍在使用，请先在 Start.cmd 窗口按 Ctrl+C，稍后重试。')
    print('PIR 0.4.2 |',TARGET)
    if '--rollback' in sys.argv:
        if input('回退到升级前的程序？将保留数据库、新增记录和模型。输入 Y 确认。').strip().lower()=='y':
            rollback(TARGET)
        return
    install(TARGET)
    print('PIR 0.4.2 INSTALL OK')
    print('双击 D:\\PIR\\Start.cmd。若本机模型已在 11439 运行，无需重复启动。')


if __name__=='__main__':
    try:
        main()
    except KeyboardInterrupt:
        sys.exit('已取消。')
    except Exception as e:
        sys.exit('PIR ERROR | '+str(e))
