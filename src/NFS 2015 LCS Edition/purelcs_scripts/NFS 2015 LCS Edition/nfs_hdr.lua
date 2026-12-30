-- NFS 2015 LCS Edition | optional native Pure 3.59 HDR step. MIT.
-- Native addHDRFilter() dofiles this file after inserting our record. We register
-- its matching renderer once; callbacks and user controls are scoped to it only.
local id = 'NFS2015Edition'
local boot = rawget(_G, 'NFS2015_EDITION_BOOT')
if type(boot) == 'table' and boot.id == id and type(boot.build) == 'function'
    and type(SPICE_HDR__addFilter) == 'function' then
    local render, init, update = boot.build()
    SPICE_HDR__addFilter(id, render, init, update)
end
return {}
