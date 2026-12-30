-- NFS 2015 LCS Edition | native Pure 3.59 callback logic. MIT.
-- update(): native prepass state and profile values; draw(): main only. Callback
-- order is native SPICE update -> render -> update_pure_script, not reversed.
local id = 'NFS2015Edition'
local function flag(pure, key)
    if type(pure) ~= 'table' or type(pure.pp) ~= 'table' or type(pure.pp.get) ~= 'function' then return nil end
    local ok, value = pcall(pure.pp.get, 'schdr.' .. id .. '.' .. key)
    if ok then return value end
    return nil
end
local function supported(pure)
    return type(pure) == 'table' and type(pure.pp) == 'table' and type(pure.system) == 'table'
        and __PURE_version == 3.59 and __PURE_fork == 'Pure LCS' and pure.system.isHDR() == true
        and pure.system.isVR() == false
end
local function clear(state)
    local v = state.ctrl.values
    v.amount, v.look, v.speed, v.vignette = 0, false, 0, 0
    state.stage, state.driving, state.speedValue, state.simTime = false, false, 0, nil
end

local M = {}
function M.update(state, pure, policy)
    if state.callbackId ~= id or state.ready ~= true or not state.renderer then return false end
    clear(state)
    if not supported(pure) or flag(pure, 'active') ~= true or flag(pure, 'stage') ~= true then return false end
    local okpp, ppEnabled = pcall(pure.pp.isEnabled)
    local okSim, sim = pcall(ac.getSim)
    if not okpp or ppEnabled ~= true or not okSim or type(sim) ~= 'table' or sim.isVRMode == true then return false end
    state.stage = true
    local v = state.ctrl.values
    v.amount = policy.unit(flag(pure, 'Look Amount'), 0.5)
    state.values.look = flag(pure, 'HDR Look') == true and sim.isLinearColorSpaceActive == true and v.amount > 0
    v.look = state.values.look
    state.driving = policy.drive_capable(sim, false)
    local speedOn = flag(pure, 'Speed') == true
    if speedOn and state.driving then
        local ok, car = pcall(ac.getCar, sim.focusedCar)
        policy.step_speed(state, sim, ok and car or nil)
        v.speed = state.driving and policy.unit(state.speedValue, 0) or 0
    else
        state.speedValue, state.simTime, v.speed = 0, nil, 0
    end
    v.vignette = flag(pure, 'Vignette') == true and policy.unit(flag(pure, 'Vignette Amount'), 0.2) or 0
    state.values.speed, state.values.vignette = v.speed, v.vignette
    local mode = flag(pure, 'NFS2015 | Style')
    if mode == 2 or mode == 3 or mode == 4 then
        state.weights[1], state.weights[2], state.weights[3] = 0, 0, 0
        state.weights[mode - 1] = 1
    else
        policy.gather_weather_into(state.weights, { pure = pure })
    end
    state.lookName, state.index = policy.look_at(state.weights)
    if state.values.look then policy.look_values(state.ctrl, state.weights) end
    -- Linear-HDR colour gating only (not weather identity or a PP filter title).
    return v.look or v.speed > 0 or v.vignette > 0
end

function M.draw(state, params, mainPass, updateExposure, rt, input)
    if state.callbackId ~= id or state.ready ~= true or state.stage ~= true or not state.renderer
        or mainPass ~= true or params == nil or type(rt) ~= 'table' or type(input) ~= 'table' then return input end
    local v = state.ctrl.values
    if not v.look and v.speed <= 0 and v.vignette <= 0 then return input end
    local ok, tex = pcall(state.renderer.draw, state, input, rt)
    if not ok or type(tex) ~= 'table' then return input end
    return tex
end
return M
