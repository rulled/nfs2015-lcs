-- NFS 2015 LCS Edition | native Pure 3.59 SPICE registration entry. MIT.
-- Loaded by the exact-stem NFS script. Registers our separate opt-in HDR pass
-- once with native addHDRFilter -> dofile nfs_hdr.lua -> SPICE_HDR__addFilter.
local id = 'NFS2015Edition'
local function activate(name, dir, p)
    if name ~= id or type(dir) ~= 'string' or type(p) ~= 'table' then return false end
    local policy = dofile(dir .. 'nfs_policy.lua')
    local boot = dofile(dir .. 'nfs_boot.lua')
    return boot.activate({ pure = p, folder = dir, id = id, policy = policy })
end
return { activate = activate }
