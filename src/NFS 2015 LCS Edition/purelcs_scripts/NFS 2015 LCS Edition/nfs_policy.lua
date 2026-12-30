-- NFS 2015 LCS Edition | compact scalar curves and monotone speed stabilizer. MIT.
-- Authored preview presets, NOT empirical visual matches to screenshots/NFS 2015.
local M = {}
local finite = function(v) return type(v) == 'number' and v == v and v > -math.huge and v < math.huge end
local unit = function(v, fallback)
    if not finite(v) then return fallback end
    if v <= 0 then return 0 elseif v >= 1 then return 1 else return v end
end
local sample = function(rows, x)
    if not finite(x) then return rows[1][2] end
    if x <= rows[1][1] then return rows[1][2] end
    for i = 2, #rows do
        local b = rows[i]
        if x <= b[1] then
            local a = rows[i - 1]
            local d = b[1] - a[1]
            return d <= 0 and a[2] or a[2] + (b[2] - a[2]) * ((x - a[1]) / d)
        end
    end
    return rows[#rows][2]
end
M.finite, M.unit, M.sample = finite, unit, sample

-- Positive channel gain weights A (red) and B (blue); green is fixed 1.0 in the
-- shader. Display-like tone curve is interpolated between ordered knots. Its 0/1
-- endpoints are fixed, slope stays positive, RGB output is non-negative. Three
-- weather profiles cross-fade each row separately. Finite curves are defined at
-- init; no per-frame string lookup or new tables.
local names = { 'night', 'overcast', 'clear' }
local curves = {
    -- In these preview presets tone curves stay fixed across profiles; gains vary.
    { slope = { { 0, 0 }, { 0.25, 0.220 }, { 0.50, 0.460 }, { 0.75, 0.721 }, { 1, 1 } }, a = { { 0, 0.98 }, { 1, 1.00 } }, b = { { 0, 1.00 }, { 1, 1.03 } } },
    { slope = { { 0, 0 }, { 0.25, 0.220 }, { 0.50, 0.460 }, { 0.75, 0.721 }, { 1, 1 } }, a = { { 0, 0.995 }, { 1, 1.01 } }, b = { { 0, 0.995 }, { 1, 1.01 } } },
    { slope = { { 0, 0 }, { 0.25, 0.220 }, { 0.50, 0.460 }, { 0.75, 0.721 }, { 1, 1 } }, a = { { 0, 1.020 }, { 1, 0.992 } }, b = { { 0, 1.015 }, { 1, 0.985 } } },
}
function M.look_values(state, weights)
    for i = 1, 16 do
        local x = (i - 1) / 15 + 1 / 30
        local s, a, b = 0, 0, 0
        for p = 1, 3 do
            local w = weights[p] or 0
            s = s + w * sample(curves[p].slope, x)
            a = a + w * sample(curves[p].a, x)
            b = b + w * sample(curves[p].b, x)
        end
        state.slope[i], state.a[i], state.b[i] = s, a, b
    end
end
function M.look_at(w)
    if (w[2] or 0) >= (w[1] or 0) and (w[2] or 0) >= (w[3] or 0) then return names[2], 2 end
    if (w[3] or 0) >= (w[1] or 0) then return names[3], 3 end
    return names[1], 1
end

-- Optional automatic weather selection via documented installed Pure world
-- getters; never inferred from speed, UI style name, or a tooltip. Missing getters
-- fail safe to Night. Pure's overcast>=0.8 is dark sky, so keep the Night preset.
-- Any available clear/rain/badness observation can narrow the middle bucket toward
-- clear only when the complete set supports it. Unclear remains overcast, safe.
local function getter(world, key)
    if type(world) ~= 'table' or type(world[key]) ~= 'function' then return nil end
    local ok, v = pcall(world[key])
    if ok and finite(v) then return v end
    return nil
end
function M.gather_weather_into(w, env)
    w[1], w[2], w[3] = 0, 0, 0
    local pure = type(env) == 'table' and env.pure
    local world = type(pure) == 'table' and pure.world
    local rawOvercast = getter(world, 'getOvercast')
    local overcast = unit(rawOvercast, nil)
    if overcast and overcast >= 0.8 then w[1] = 1; return end
    local coverage = getter(world, 'getCloudCoverage')
    local badness = getter(world, 'getBadness')
    local rain = getter(world, 'getRainFX_Intensity')
    local wet = getter(world, 'getRainFX_Wetness')
    -- If only static-named weather is present, classify only supported explicit
    -- fields; no weather parameter lookup by guessed weather family names.
    if coverage == nil or overcast == nil or badness == nil or rain == nil or wet == nil then
        w[1] = 1
        return
    end
    local clear = unit(coverage, 1) <= 0.25 and unit(overcast, 1) <= 0.25
        and unit(badness, 1) <= 0.05 and unit(rain, 1) <= 0.05 and unit(wet, 1) <= 0.10
    if clear then
        local mid = 1 - unit(overcast, 0) * 2
        if mid < 0 then mid = 0 elseif mid > 1 then mid = 1 end
        w[2], w[3], w[1] = mid, 1 - mid, 0
    else
        w[1], w[2], w[3] = 0, 1, 0
    end
end

-- Camera enum documented in installed SDK: 0=Cockpit 1=Car 2=Drivable. Require
-- live simulation snapshot, no replay/free/showroom/menu/VR. Do not treat numeric
-- camera motion as driver or vehicle speed. Return stable bool only.
local driving = { [0] = true, [1] = true, [2] = true }
function M.drive_capable(sim, withReplay)
    if type(sim) ~= 'table' then return false end
    if sim.isPaused ~= false or sim.isReplayActive == true or sim.isInMainMenu ~= false
        or sim.isShowroomMode ~= false or sim.isFreeCameraOutside ~= false
        or sim.isPreviewsGenerationMode ~= false or sim.isHalted ~= false
        or sim.isCameraTransition ~= false or sim.isVRMode ~= false or sim.isLive ~= true
        or sim.isWindowForeground ~= true then return false end
    local index = sim.focusedCar
    return finite(index) and index >= 0 and index < 16777216 and index == math.floor(index)
        and driving[sim.cameraMode] == true
end

-- Single monotone low-pass scalar: km/h -> clamped zero .. one; ramp only above 90,
-- plateau near 280. Driven by vehicle speed, not camera position/velocity. Sim
-- gameTime advances only on live focus; dt spikes and resets fail safe to target.
-- No oscillation/time phase/randomness and no branch conditions on colour tables.
function M.step_speed(state, sim, car)
    local dt = type(sim) == 'table' and sim.dt
    local gt = type(sim) == 'table' and sim.gameTime
    local invalid = type(dt) ~= 'number' or not (dt == dt) or dt <= 0 or dt > 0.25
    local ready = M.drive_capable(sim, false) and finite(gt) and gt >= 0 and not invalid
    local v = type(car) == 'table' and car.speedKmh
    local target = finite(v) and v >= 0 and v <= 2000 and unit((v - 90) / 190, 0) or 0
    local prev = state.speedValue
    if prev == nil then prev = 0 end
    prev = prev == prev and math.max(0, math.min(1, prev)) or 0
    if not ready or not finite(v) or v < 0 or v > 2000 then
        state.speedValue, state.simTime = 0, nil
        return
    end
    local last = state.simTime
    if finite(last) and last >= 0 and gt >= last and gt - last <= dt then
        local elapsed = gt == last and 0 or dt
        local alpha = 1 - math.exp(-elapsed / 0.2)
        state.speedValue = math.max(prev, prev + (target - prev) * alpha)
        state.speedValue = state.speedValue + 0
    else
        state.speedValue = target
    end
    state.simTime = gt
end
return M
