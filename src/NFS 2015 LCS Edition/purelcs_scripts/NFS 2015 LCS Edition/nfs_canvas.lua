-- NFS 2015 LCS Edition. Lane adapter for the Pure HDR binding. No C FFI allocation.
local M = {}
function M.vec3(x, y, z)
    if M.available == false then return nil end
    return vec3(x, y, z or 0)
end
function M.vec2(x, y)
    if M.available == false then return nil end
    return vec2(x, y)
end
function M.draw(params) return M.canvas:updateWithShader(params) end
function M.rebuild(render)
    if M.available == false then return nil end
    local canvas = ui.ExtraCanvas(vec2(render.x, render.y), 1, render.TextureFormat.R16G16B16A16.Float)
    local ok, v = pcall(canvas.size, canvas)
    if ok and v and v.x == render.x and v.y == render.y then return canvas end
    if M.available then pcall(canvas.dispose, canvas) end
    return nil
end
function M.sizeValid(rt, canvas)
    local ok, v = pcall(canvas.size, canvas)
    return ok and type(v) == 'table' and v.x == rt.x and v.y == rt.y
end
return M
