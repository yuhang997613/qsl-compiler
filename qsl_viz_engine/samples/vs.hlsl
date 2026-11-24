// vs.hlsl — vertex shader sample (weave-shader 多着色编译后端演示)
struct VSOut {
    float4 pos : SV_Position;
    float2 uv : TEXCOORD;
};

cbuffer cb0 : register(b0) {
    float4x4 mvp;
};

VSOut VSMain(float3 pos : POSITION, float2 uv : TEXCOORD) {
    VSOut output;
    output.pos = mul(mvp, float4(pos, 1.0));
    output.uv = uv;
    return output;
}