const vm = require("node:vm");
const fs = require("node:fs");
const assert = require("node:assert/strict");
let emit, retry, pending, tries=0;
const writes=[];
const events={
  onInfoUpdates2:{addListener:fn=>emit=fn},
  onError:{addListener(){}},
  setRequiredFeatures(features,done){done({success:++tries>1})},
  getInfo(done){done({success:true,res:{match_info:{inventory:'{"a":1}'}}})}
};
const io={paths:{localAppData:"local"},enums:{eEncoding:{UTF8:"utf8"}},
  writeFileContents(path,body,encoding,uac,done){
    assert.equal(path,"local/TennoOverlayRU/overwolf-snapshot.json");
    writes.push(JSON.parse(body).inventory);pending=done;
  }};
vm.runInNewContext(fs.readFileSync("overwolf-bridge/background.js","utf8"),
  {overwolf:{games:{events},io},setTimeout:f=>retry=f,console:{error(){}}});
retry();
pending({success:true});
emit({key:"inventory",value:{a:2}});
emit({info:{game_info:{inventory:{a:1}}}});
pending({success:true});
pending({success:true});
assert.deepEqual(writes,[{a:1},{a:2},{a:1}]);
console.log("Bridge OK");
