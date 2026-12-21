const assert=require('node:assert/strict');
(async()=>{
 const {validateDataset}=await import('./supabase/functions/miracle77/index.mjs');
 const v='a'.repeat(64),r={id:'point',dataset_version:v,type:'科技執法',coordinate_status:'verified',geometry_type:'Point',latitude:'24',longitude:'121'};
 const c={dataset_version:v,row_count:1,rows:[r]};
 assert.equal(validateDataset([r],c,1).length,1);
 assert.throws(()=>validateDataset([r,r],c,1));
 assert.throws(()=>validateDataset([{...r,latitude:'0'}],c,1));
 assert.throws(()=>validateDataset([{...r,dataset_version:'b'.repeat(64)}],c,1));
 assert.throws(()=>validateDataset([r],{...c,row_count:2},1));
 assert.throws(()=>validateDataset([r],c,10));
 assert.throws(()=>validateDataset([r],{...c,rows:[{...r,location:'different'}]},1));
 console.log('7 dataset synchronization validation checks passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
