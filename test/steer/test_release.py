"""Exercise the actual queue transaction with in-memory storage, no server or model."""
import ast
import asyncio
import copy
import sys
import time
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from uuid import uuid4

SOURCE = Path(__file__).resolve().parents[2] / 'backend/open_webui/utils/subagents.py'


class ReleaseTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = dict(id='r', role='assistant', model='openclaw_gateway.default', done=False, childrenIds=['a','b'])
        self.chat = NS(user_id='owner', current_message_id='r', chat={})
        self.messages = {'r': root}
        for key in root['childrenIds']:
            self.messages[key] = dict(id=key, role='user', model=root['model'], user_id='owner', parentId='r',
                                      meta={'status':'pending'}, content=key, childrenIds=[])

        @asynccontextmanager
        async def transaction(chat_id):
            yield None, self.chat

        self.handler = AsyncMock()
        self.req = NS(app=NS(state=NS(redis=None, CHAT_COMPLETION_HANDLER=self.handler)))
        self.active = AsyncMock(return_value=True)
        env = dict(globals(), Request=object, _parent_locks={}, has_active_runs=self.active,
                   Users=NS(get_user_by_id=AsyncMock(return_value=NS(id='owner',name='Owner'))),
                   Chats=NS(_chat_transaction=transaction), is_verified_user=lambda user: True,
                   ChatMessages=NS(get_messages_map_by_chat_id=AsyncMock(return_value=self.messages),
                                   delete_message_ids_by_chat_id=AsyncMock(), upsert_message=AsyncMock()),
                   has_pending_tool_approval=lambda out: False, get_message_list=lambda msgs,mid: [msgs[mid]],
                   machine_id_of=lambda run: None, _build_request=AsyncMock(return_value=NS(state=NS())))
        tree = ast.parse(SOURCE.read_text())
        tree.body = [f for f in tree.body if getattr(f,'name',None) in ('process_pending_internal_messages','_steer_anchor')]
        exec(compile(tree,str(SOURCE),'exec'),env)
        self.release = env['process_pending_internal_messages']
        self.enterContext(patch.dict(sys.modules, {'open_webui.socket.main':NS(sio=NS(emit=AsyncMock()))}))

    async def send(self, owner='owner'):
        return await self.release(self.req,'chat',owner,{},steer_id='a')

    async def test_double_click_releases_only_selected(self):
        results = await asyncio.gather(self.send(), self.send())
        self.assertEqual(results.count(True),1)
        self.handler.assert_awaited_once()
        form = self.handler.await_args.args[1]
        self.assertEqual(form['session_id'],'openclaw-steer:chat')
        self.assertEqual(form['user_message']['content'],'a')
        self.assertEqual(self.messages['b']['meta']['status'],'pending')

    async def test_again_after_ack(self):
        self.assertTrue(await self.send())
        self.messages[self.chat.current_message_id]['done'] = True
        self.assertTrue(await self.release(self.req,'chat','owner',{},steer_id='b'))
        self.assertEqual(self.handler.await_count,2)

    async def test_rejections_never_consume(self):
        self.assertFalse(await self.send('other'))
        self.active.return_value=False
        self.assertFalse(await self.send())
        self.active.return_value=True
        original=self.messages['a']
        for change in [dict(content='/stop'), dict(files=['x']), dict(parentId='other'), dict(user_id='other'),
                       dict(meta={'internal':True,'type':'message'}),dict(childrenIds=['child']),dict(model='other')]:
            self.messages['a']={**original, **change}
            self.assertFalse(await self.send())
        self.messages['a']=original
        self.messages['r']['done']=True
        self.assertFalse(await self.send())
        self.handler.assert_not_awaited()
        self.assertEqual(set(self.messages),{'a','b','r'})
