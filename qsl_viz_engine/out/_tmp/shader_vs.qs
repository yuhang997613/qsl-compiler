// weave-shader qslc-core | stage=vertex entry=VSMain
let mvp: scalar = 0; // cbuffer cb0.mvp (slot 0)
let pos: wave = wgeo(0, 0); // input pos
let uv: wave = wtex(0, 1); // input uv
let t0: float4 = float4(pos, 1);
let t1: wave = wpmat(mvp, t0);
output.pos = t1;
output.uv = uv;
return output.pos;
barrier;
