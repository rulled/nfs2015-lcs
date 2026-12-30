// NFS 2015 LCS Edition | optional Pure LCS 3.59 HDR stage. MIT; authored source.
// No YEBIS emulation, LUT, display transfer, DOF, depth claim, or lens distortion.
// All targets are authored preview presets, NOT a measured visual match to NFS.
// Scalar floats are packed separately. NFS_RowN is a vec3 (display-like mapped
// code, display-scale positive A, positive B), each equals 1 for neutral white.
// Separate tables avoid relying on a guessed cbuffer array layout.
float gAmount; float gLook; float gSpeedAmount; float gVignetteAmount;
float gAspect; float gStep;
float3 NFS_Row1; float3 NFS_Row2; float3 NFS_Row3; float3 NFS_Row4;
float3 NFS_Row5; float3 NFS_Row6; float3 NFS_Row7; float3 NFS_Row8;
float3 NFS_Row9; float3 NFS_Row10; float3 NFS_Row11; float3 NFS_Row12;
float3 NFS_Row13; float3 NFS_Row14; float3 NFS_Row15; float3 NFS_Row16;

// Continuous piecewise-linear curve on a bounded preview coordinate. Saturated
// upper knot at 1, no hard clip of the original HDR: the forward shoulder is
// x/(0.2+x), and the same in-domain inverse is applied to the result. This is
// NOT a tonemap or sRGB encode; original LCS still does exposure and output.
float3 NFS_sampleRow(float x) {
    x = saturate(x) * 15.0; float i = floor(x); float t = x - i;
    float3 a = NFS_Row1, b = NFS_Row2;
    if (i >= 1.0) { a = b; b = NFS_Row3; }
    if (i >= 2.0) { a = b; b = NFS_Row4; }
    if (i >= 3.0) { a = b; b = NFS_Row5; }
    if (i >= 4.0) { a = b; b = NFS_Row6; }
    if (i >= 5.0) { a = b; b = NFS_Row7; }
    if (i >= 6.0) { a = b; b = NFS_Row8; }
    if (i >= 7.0) { a = b; b = NFS_Row9; }
    if (i >= 8.0) { a = b; b = NFS_Row10; }
    if (i >= 9.0) { a = b; b = NFS_Row11; }
    if (i >= 10.0) { a = b; b = NFS_Row12; }
    if (i >= 11.0) { a = b; b = NFS_Row13; }
    if (i >= 12.0) { a = b; b = NFS_Row14; }
    if (i >= 13.0) { a = b; b = NFS_Row15; }
    if (i >= 14.0) { a = b; b = NFS_Row16; }
    return lerp(a, b, t);
}
float3 NFS_grade(float3 scene, float3 row) {
    float3 c = max(scene, 0.0);
    float3 q = c / (0.2 + c);
    float3 code = float3(NFS_sampleRow(q.r).x, NFS_sampleRow(q.g).x, NFS_sampleRow(q.b).x);
    float3 linear = code / max(1.0 - code, 0.001);
    // Chromatic A/B multiply as independent weights for R and B; white stays white.
    // No channel matrix and no negative radiance. Max chained scaling is <=3.4.
    return linear * float3(row.y, 1.0, row.z);
}

float4 main(PS_IN pin) {
    float2 uv = pin.Tex;
    float2 centered = uv * 2.0 - 1.0;
    float dist = length(centered);
    float radial = saturate(1.0 - dist);
    float extent = gSpeedAmount * 0.004 * radial * radial;
    float3 hdr = 0.0;
    [unroll] for (int i = 0; i < 7; ++i) {
        float2 sUV = uv - centered * extent * ((float)i / 6.0);
        hdr += max(txInput.SampleLevel(samLinearClamp, sUV, 0).rgb, 0.0);
    }
    hdr /= 7.0;
    float4 original = txInput.SampleLevel(samLinearSimple, uv, 0);
    // Either original or integrated radial/vignette result. Both modules Off plus
    // look Off is a single input read; no extra copy or second screen-space stage.
    float edge = saturate(dist - 0.4) / 0.6;
    float vig = 1.0 - gVignetteAmount * edge * edge;
    float3 col = (gSpeedAmount > 0.0 || gVignetteAmount > 0.0) ? (hdr * vig) : original.rgb;
    if (gLook > 0.0 && gAmount > 0.0) {
        float3 row = NFS_sampleRow(gAmount);
        col = lerp(col, NFS_grade(col, row), saturate(gLook));
    }
    // Preserve original alpha and non-negative RGB. No final sRGB/tonemap
    // replacement, no feedback to a previous output; native LCS writer runs after.
    return float4(max(col, 0.0), original.a);
}
