-- NFS 2015 LCS Edition | opt-in native Pure 3.59 script. MIT.
-- HDR pass is not generic Scriptable Filter, doesn't replace YEBIS or write global
-- settings. This runs only for the selected NFS 2015 LCS Edition PP stem.

function init_pure_script()
    pure.script.setVersion(1.0)
    pure.script.setAuthor('NFS 2015 LCS Edition contributors')
    pure.script.resetSettingsWithNewVersion()
    pure.script.ui.addPage('NFS 2015 LCS')
    pure.script.ui.addText('Preview; not an image-matched NFS look. Off keeps stock Pure LCS.')
    pure.script.ui.addCheckbox('stage', false, 'Master. Passes through stock unless optional NFS HDR Look is also on.')
    pure.script.ui.addRadioButtons('NFS2015 | Style', 1, 'Automatic, Night, Overcast, Clear')
    pure.script.ui.addCheckbox('HDR Look', false, 'Optional display-referred grade in scene HDR; no YEBIS/LUT settings.')
    pure.script.ui.addSliderFloat('Look Amount', 0.5, 0, 1, 'Strength of the optional grade.')
    pure.script.ui.addCheckbox('Speed', false, 'Optional radial motion; live focused driver cameras only.')
    pure.script.ui.addSliderFloat('Speed Amount', 0.5, 0, 1, 'Peak UV radial radius 0.004; no shake or camera speed.')
    pure.script.ui.addCheckbox('Vignette', false, 'Optional mild edge falloff; does not change native PP vignetting.')
    pure.script.ui.addSliderFloat('Vignette Amount', 0.2, 0, 0.4, 'Peak edge reduction fraction; default 0.10.')
    local okf, dir = pcall(pure.script.getFolder)
    if not okf or type(dir) ~= 'string' or dir == '' or type(pure.system) ~= 'table' then return end
    if __PURE_version ~= 3.59 or __PURE_fork ~= 'Pure LCS' or pure.system.isVR() ~= false or pure.system.isHDR() ~= true then return end
    local scriptRoot = dir .. '\\NFS 2015 LCS Edition\\'
    local ok, boot = pcall(dofile, scriptRoot .. 'nfs_bootstrap.lua')
    if ok and type(boot) == 'table' and type(boot.activate) == 'function' then return boot.activate('NFS2015Edition', scriptRoot, pure) end
end

function set_pure_script()
    -- Pure seeded config is still being initialized. No getValue/set/save here.
end

function update_pure_script(dt)
    -- The registered native HDR callback owns the stage and its default opt-in.
    -- This hook never changes native PP objects, other scripts, or static save config.
    -- No live timers here: all timing belongs to the single gated HDR callback update.
end

return { script = 'NFS 2015 LCS Edition', hdrStage = id }
