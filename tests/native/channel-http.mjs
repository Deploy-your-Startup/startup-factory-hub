import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {setTimeout as delay} from 'node:timers/promises';
import {issue} from '../../scripts/channel-api.mjs';

const factory = process.argv[2];
const key = await readFile(process.env.FACTORY_LOCAL_UI_KEY_FILE,'utf8');
const policy = {factory,channel:'support',actors:['tester'],expires:Date.now()+120000};
const token = issue(key,policy);
const binding = {actor:'tester',thread:'second',channel:'support'};
const opening = {start:true,text:'Add a greeting',event:'once'};
await import('../../scripts/serve-ui.mjs');

const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==','base64');
async function upload(name, fields={}, status=200) {
  const {bearer=token,actor=binding.actor,channel=binding.channel} = fields;
  const result = await fetch('http://127.0.0.1:18787/api/v1/conversations/attachments',{
    method:'POST',body:png,headers:{authorization:'Bearer '+bearer,'x-factory-actor':actor,'x-factory-channel':channel}
  });
  assert.equal(result.status,status);
  return {id:(await result.json()).id,name};
}

async function send(fields={}, status=200, bearer=token) {
  const result = await fetch('http://127.0.0.1:18787/api/v1/conversations',{
    method:'POST',headers:{authorization:'Bearer '+bearer},
    body:JSON.stringify({...binding,...fields})
  });
  assert.equal(result.status,status);
  return result.json();
}

try {
  await send({...opening,actor:'stranger'},403);
  await send({...opening,channel:'elsewhere'},403);
  await send(opening,403,issue(key,{...policy,expires:1}));
  await send(opening,403,'invalid');
  await upload('no.png',{actor:'stranger'},403);
  await upload('no.png',{channel:'elsewhere'},403);
  await upload('no.png',{bearer:'invalid'},403);
  const lost = {id:'f'.repeat(32),name:'lost.png'};
  assert.match((await send({...opening,attachments:[lost]},422)).detail,/lost.png is no longer available/);
  await send({},404);
  opening.attachments = [await upload('screen.png')];
  const first = await send({...opening,factory:'000000000000'});
  assert.ok(first.run);
  assert.equal((await send(opening)).run,first.run);
  let revised;
  for (let i=0;i<120;i++) {
    const view = await send();
    assert.equal(view.terminal,false,view.text);
    if (view.actions.length) {
      // This project skips the draft offer. It goes directly to plan approval.
      const reject = view.actions.find(a=>a.label==='Reject');
      assert.ok(reject,JSON.stringify(view.actions));
      assert.match(view.text,/Feature plan/);
      if (!revised) {
        const revise = view.actions.find(a=>a.label==='Revise');
        const change = {action:revise.id,text:'Use this picture',event:'revise'};
        await send({...change,attachments:[lost]},422);
        await send({action:reject.id,event:'wrong',attachments:[lost]},409);
        change.attachments = [await upload('detail.png')];
        await send(change);
        await send(change);
        revised = reject.id;
        await delay(500);
        continue;
      }
      if (reject.id === revised) {
        await delay(500);
        continue;
      }
      await send({action:'invalid',event:'stale'},409);
      const submission={action:reject.id,event:'reject'};
      await send(submission);
      await send(submission);
      for (let n=0;n<40;n++) {
        const last=await send();
        if (last.terminal) {
          assert.deepEqual(last.actions.map(a=>a.label),['Factory Engineer']);
          const click={action:last.actions[0].id,event:'inspect'};
          await send({...click,text:'apply'},409);
          const diagnostic=await send(click);
          assert.equal(diagnostic.run,first.run);
          assert.equal(diagnostic.terminal,true);
          assert.match(diagnostic.text,/original run and line are unchanged/);
          assert.deepEqual(diagnostic.actions,[]);
          assert.deepEqual(await send(click),diagnostic);
          assert.deepEqual(await send(),diagnostic);
          await send({...click,event:'expired'},409);
          console.log('PASS client capability, files, second line, replay and terminal delivery');
          process.exit(0);
        }
        await delay(500);
      }
      assert.fail('Reject did not finish the order');
    }
    await delay(500);
  }
  assert.fail('No actions were offered');
} catch (error) {
  console.error(error);
  process.exit(1);
}
