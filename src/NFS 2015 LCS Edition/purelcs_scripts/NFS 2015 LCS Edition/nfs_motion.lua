-- NFS 2015 LCS Edition | optional bounded radial-motion stage. MIT.
-- Pure scalar HDR visibility; render lambda is owned by nfs_hdr; this lane
-- owns only documentation and the speed-effect eligibility contract.
local M = {}
function M.new(env, policy)
    if env.mode ~= 'NFS2015Edition' then return nil end
    return {
        sampleBudget = 8,
        maxUvRadius = 0.004,
        unit = 'uv-displacement', -- not physical motion blur or a claim of camera-relative parallax.
        samplesEnabled = function(ready, mainPass, look, speed, vignette)
            return ready and mainPass == true and not (not look and speed == 0 and vignette == 0)
        end,
    }
end
return M
