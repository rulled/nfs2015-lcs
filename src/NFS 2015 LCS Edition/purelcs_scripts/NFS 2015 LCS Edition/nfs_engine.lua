-- NFS 2015 LCS Edition | CSP shader adapter. MIT. Engine-owned ABI, not new C/FFI.
-- The table constructor is a reusable table holding two scalar RGB gains per row.
-- We declare the vec3 fields individually in HLSL, not as a guessed cbuffer matrix
-- or array. Vec3/scalar semantics and ExtraCanvas submission match installed
-- MagicBloom.lua / Sky_effect.lua; this authored adapter does not read private
-- engine bindings or FFI. Texture format fixed half-float is the observed HDR
-- format (SKYVignette / Pure HDR sources) and not a general screenshot claim.
local M = {}

local function validSize(rt)
    return type(rt) == 'table' and type(rt.x) == 'number' and type(rt.y) == 'number'
        and rt.x == rt.x and rt.y == rt.y and rt.x >= 16 and rt.y >= 16 and rt.x <= 16384 and rt.y <= 16384
end
local function set3(target, x, y, z)
    if type(target) ~= 'table' then return false end
    if type(target.set) == 'function' then
        local ok, err = pcall(target.set, target, x, y, z)
        return ok
    end
    target.x, target.y, target.z = x, y, z
    return target.x == x and target.y == y and target.z == z
end

function M.create(state, ctrl, policy)
    local canvas, params, retired = nil, nil, {}
    local function init(state2, folder, rt)
        if type(folder) ~= 'string' or not validSize(rt) then return false end
        local path = folder .. 'nfs_hdr.fx'
        if not file_exists(path) then return false end
        local nextCanvas = ui.ExtraCanvas(vec2(rt.x, rt.y), 1, render.TextureFormat.R16G16B16A16.Float)
        if type(nextCanvas) ~= 'table' or type(nextCanvas.updateWithShader) ~= 'function'
            or type(nextCanvas.size) ~= 'function' then return false end
        local ok, size = pcall(nextCanvas.size, nextCanvas)
        if not ok or not validSize(size) or size.x ~= rt.x or size.y ~= rt.y then return false end
        canvas, state2.canvas = nextCanvas, nextCanvas
        state2.rt = { x = rt.x, y = rt.y }
        state2.shaderPath = path
        state2.owners[#state2.owners + 1] = canvas
        params = { shader = path, blendMode = render.BlendMode.Opaque, depthMode = render.DepthMode.Off,
            textures = { txInput = 'dynamic::pp::hdr' },
            values = { gAmount = 0, gLook = 0, gSpeedAmount = 0, gVignetteAmount = 0, gAspect = 1, gStep = 1 / 15 },
            cacheKey = 1 }
        for i = 1, 16 do
            params.values['NFS_Row' .. i] = vec3(0.5, 1, 1)
        end
        return true
    end
    local function resize(state2, rt)
        if #state2.owners > 2 then return false end -- guard repeated resize churn within one session
        local nextCanvas = ui.ExtraCanvas(vec2(rt.x, rt.y), 1, render.TextureFormat.R16G16B16A16.Float)
        if type(nextCanvas) ~= 'table' or type(nextCanvas.size) ~= 'function' then return false end
        local ok, size = pcall(nextCanvas.size, nextCanvas)
        if not ok or not validSize(size) or size.x ~= rt.x or size.y ~= rt.y then return false end
        retired[#retired + 1] = canvas
        canvas, state2.canvas = nextCanvas, nextCanvas
        state2.rt.x, state2.rt.y = rt.x, rt.y
        state2.owners[#state2.owners + 1] = canvas
        state2.renderValid = false
        return true
    end
    local function draw(state2, input, rt)
        if not params or not canvas or not validSize(rt) or type(input) ~= 'table' then return nil end
        if rt.x ~= state2.rt.x or rt.y ~= state2.rt.y then
            if not pcall(resize, state2, rt) then return nil end
        end
        params.textures.txInput = input -- actual previous native stage, never hard-coded global
        params.shader = state2.shaderPath
        for i = 1, 16 do
            local row = params.values['NFS_Row' .. i]
            if not set3(row, policy.unit(ctrl.slope[i], 0.5), policy.unit(ctrl.a[i], 1), policy.unit(ctrl.b[i], 1)) then return nil end
        end
        params.values.gAmount = ctrl.values.amount
        params.values.gLook = ctrl.values.look and 1 or 0
        params.values.gSpeedAmount = ctrl.values.speed
        params.values.gVignetteAmount = ctrl.values.vignette
        params.values.gAspect = rt.x / rt.y
        params.values.gStep = 1 / 15
        local ok, result = pcall(canvas.updateWithShader, canvas, params)
        if not ok or result == false then return nil end
        return canvas
    end
    local function release()
        -- Retire only our own not-current outputs when Pure's resolution callback
        -- fires, then dispose all own results on full script reload. Do not call
        -- this in a live return or dispose the upstream input (not our owner).
        for i = 1, #retired do
            local c = retired[i]
            if type(c) == 'table' and type(c.dispose) == 'function' then pcall(c.dispose, c) end
        end
        retired = {}
    end
    local function dispose(state2)
        for i = 1, #state2.owners do
            local c = state2.owners[i]
            if type(c) == 'table' and type(c.dispose) == 'function' then pcall(c.dispose, c) end
        end
        retired, canvas, params = {}, nil, nil
        state2.owners, state2.canvas, state2.renderValid = {}, nil, false
    end
    return { init = init, draw = draw, release = release, dispose = dispose }
end
M.validSize = validSize
return M
