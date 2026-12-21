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
  await send({},404);
  const first = await send({...opening,factory:'000000000000'});
  assert.ok(first.run);
  assert.equal((await send(opening)).run,first.run);
  for (let i=0;i<60;i++) {
    const view = await send();
    assert.equal(view.terminal,false);
    if (view.actions.length) {
      // This project skips the draft offer. It goes directly to plan approval.
      const reject = view.actions.find(a=>a.label==='Reject');
      assert.ok(reject,JSON.stringify(view.actions));
      assert.match(view.text,/Feature plan/);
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
          console.log('PASS client capability, second line, replay and terminal delivery');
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
