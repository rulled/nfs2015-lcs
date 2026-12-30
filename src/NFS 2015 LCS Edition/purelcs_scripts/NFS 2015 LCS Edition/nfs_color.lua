-- NFS 2015 LCS Edition | optional colour stage contract. MIT.
-- The installed LCS HDR path is validated with sim.isLinearColorSpaceActive.
-- Gamma/unknown scene colour is returned untouched; never pow() a generic HDR curve.
local M = {}
function M.allowed(policy, sim)
    return type(sim) == 'table' and sim.isLinearColorSpaceActive == true and policy.enabled(true) == true
end
function M.samples(sim, look, amount)
    return M.allowed({ enabled = function(v) return v == true end }, sim) and type(look) == 'boolean' and look
        and type(amount) == 'number' and amount == amount and amount > 0 and amount <= 1
end
function M.preset(w, mode)
    w[1], w[2], w[3] = 0, 0, 0
    if mode == 2 or mode == 3 or mode == 4 then w[mode - 1] = 1 end
    return mode == 2 or mode == 3 or mode == 4
end
return M
