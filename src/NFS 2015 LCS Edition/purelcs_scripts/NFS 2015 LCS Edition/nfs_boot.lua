-- NFS 2015 LCS Edition | activation via Pure 3.59 native addHDRFilter. MIT.
-- A registered loader records this HDR entry and synchronously dofiles our
-- registration helper. No global override, generic LDR hook, or FFI access.
local M = {}
function M.activate(env)
    local id, dir, pure = env.id, env.folder, env.pure
    if id ~= 'NFS2015Edition' or type(dir) ~= 'string' or type(pure) ~= 'table'
        or type(pure.pp) ~= 'table' or type(pure.pp.spice) ~= 'table'
        or type(pure.pp.spice.addHDRFilter) ~= 'function' or type(SPICE_HDR__addFilter) ~= 'function'
        or type(pure.system) ~= 'table' or pure.system.isHDR() ~= true or pure.system.isVR() ~= false then return false end
    local policy = env.policy
    local engine = assert(dofile(dir .. 'nfs_engine.lua'))
    local logic = assert(dofile(dir .. 'nfs_logic.lua'))
    local state = {
        callbackId = id, owners = {}, weights = { 1, 0, 0 },
        ctrl = { slope = {}, a = {}, b = {}, values = { amount = 0, look = false, speed = 0, vignette = 0 } },
        values = { look = false, speed = 0, vignette = 0 },
    }
    for i = 1, 16 do
        state.ctrl.slope[i], state.ctrl.a[i], state.ctrl.b[i] = 0.5, 1, 1
    end
    local rt = render.getRenderTargetSize()
    if not engine.validSize(rt) then return false end
    state.rt = { x = rt.x, y = rt.y }
    state.renderer = engine.create(state, state.ctrl, policy)
    -- Capture active output size. Subsequent changes fail closed and are rebindable
    -- by reload; no hidden dispose of output in the callback or upstream globals.
    if not state.renderer.init(state, dir .. '\\', rt) then
        state.callbackId = nil
        return false
    end
    state.ready = true
    if type(OnResolutionChange) == 'table' then
        OnResolutionChange[#OnResolutionChange + 1] = function()
            if state.callbackId == id and state.ready == true then
                -- native notifications can happen before old textures are used:
                -- invalidate until reload instead of releasing a live previous result.
                state.stage, state.ready = false, false
            end
        end
    end
    local function init(folder)
        return type(folder) == 'string' and folder == (dir .. '\\') and state.ready == true
    end
    local function update(dt, ctrl)
        if state.callbackId ~= id or state.ready ~= true then return false end
        local ok, active = pcall(logic.update, state, pure, policy)
        if not ok then state.ready, state.stage = false, false; return false end
        return active == true
    end
    local function render(params, exposure, mainPass, updateExposure, rtSize, input)
        if state.callbackId ~= id or state.ready ~= true then return input end
        return logic.draw(state, params, mainPass, updateExposure, rtSize, input)
    end
    -- Transient handoff is our own builder interface for the immediately dofiled
    -- registration helper, not a patch to the existing SPICE_HDR__addFilter.
    -- Native addHDRFilter -> record -> dofile -> native addFilter sequence intact.
    rawset(_G, 'NFS2015_EDITION_BOOT', { id = id, build = function() return render, init, update end })
    local ok, registered = pcall(pure.pp.spice.addHDRFilter, id, dir .. 'nfs_hdr.lua', state.ctrl)
    rawset(_G, 'NFS2015_EDITION_BOOT', nil)
    if not ok or registered == false then
        state.ready, state.callbackId = false, nil
        if state.renderer and state.renderer.dispose then pcall(state.renderer.dispose, state) end
        return false
    end
    state.registered = id
    return true
end
return M
