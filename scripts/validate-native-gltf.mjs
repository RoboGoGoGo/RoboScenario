import assert from 'node:assert/strict';
import {readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const validator=require(path.resolve('runs/room-renderer/node_modules/gltf-validator'));
const source=path.resolve(process.argv[2]);assert(source.endsWith('.gltf'));
const folder=path.dirname(source);
const report=await validator.validateBytes(new Uint8Array(await readFile(source)),{
  uri:path.basename(source), format:'gltf', maxIssues:10000,
  externalResourceFunction:async uri=>{
    const target=path.resolve(folder,decodeURIComponent(uri));
    assert(target.startsWith(folder+path.sep),'Resource escapes the native export');
    return new Uint8Array(await readFile(target));
  },
});
await writeFile(path.join(folder,'khronos-validation.json'),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({errors:report.issues.numErrors,warnings:report.issues.numWarnings,infos:report.issues.numInfos,messages:report.issues.messages.slice(0,5)}));
assert.equal(report.issues.numErrors,0,'The independent glTF validator rejected the native export');
