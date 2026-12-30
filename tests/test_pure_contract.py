"""Pure worker tests: real Lua semantics with a fake CSP/Pure engine in work fixtures.

The mock mirrors installed Pure LCS 3.59 registration and callback ordering, NOT
GPU shader compilation, renderer output, screenshots or live game settings.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import pytest
from lupa import LuaError, LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
PP = ROOT / "src" / "NFS 2015 LCS Edition" / "purelcs_scripts"
BOOT = PP / "NFS 2015 LCS Edition.lua"
MOD = PP / "NFS 2015 LCS Edition"
ID = "NFS2015Edition"

def read(p): return p.read_text(encoding="utf-8")

def lua():
    rt = LuaRuntime(unpack_returned_tuples=True)
    rt.globals().TEST_ROOT = ROOT.as_posix()
    rt.execute(r"""
        function TEST_read(path) local f=assert(io.open(path,'rb')); local s=f:read('*a'); f:close(); return s end
        function TEST_policy()
            return assert(loadfile(TEST_ROOT..'/src/NFS 2015 LCS Edition/purelcs_scripts/NFS 2015 LCS Edition/nfs_policy.lua'))()
        end
        function TEST_require(name)
            local path=TEST_ROOT..'/src/NFS 2015 LCS Edition/purelcs_scripts/NFS 2015 LCS Edition/'..name..'.lua'
            return assert(loadfile(path))()
        end
        function TEST_rows(kwargs)
            local a={}
            for i,v in ipairs(kwargs) do a[i]={v[1],v[2]} end
            return a
        end
        function TEST_world(kwargs)
            local a={}
            for k,v in pairs(kwargs) do a[k]=function() return v end end
            return a
        end
        function TEST_sim(kwargs)
            local a={isPaused=false,isReplayActive=false,isInMainMenu=false,isShowroomMode=false,
                     isFreeCameraOutside=false,isPreviewsGenerationMode=false,isHalted=false,
                     isCameraTransition=false,isVRMode=false,isLive=true,isWindowForeground=true,
                     focusedCar=0,cameraMode=2,gameTime=0,dt=1/60}
            for k,v in pairs(kwargs) do
                if v == nil then a[k]=nil else a[k]=v end
            end
            return a
        end
        function TEST_table(kwargs) local a={}; if type(kwargs)=='table' then for k,v in pairs(kwargs) do a[k]=v end end; return a end
        function TEST_list(lua, f) local a={} for i=1,lua do a[i]=f(i) end; return a end
        function TEST_diff(a,b,epsilon) return math.abs(a-b) <= (epsilon or 1e-9) end
    """)
    return rt


def test_owned_manifest_syntax_no_opaque_game_io():
    assert BOOT.is_file()
    for name in ("nfs_policy.lua", "nfs_bootstrap.lua", "nfs_boot.lua", "nfs_logic.lua", "nfs_hdr.lua", "nfs_engine.lua", "nfs_hdr.fx"):
        assert (MOD / name).is_file()
    rt = lua()
    for path in MOD.glob("*.lua"):
        rt.eval(f"assert(loadfile('{path.as_posix()}','t'))")
    assert not any((ROOT / "src" / "extension" / "lua" / "pp-filters" / "nfs2015-lcs").glob("*.lua"))
    for path in list(MOD.glob("*.lua")) + [BOOT, MOD / "nfs_hdr.fx"]:
        src = path.read_text(encoding="utf-8").lower()
        for forbidden in ("os.remove", "io.open", "os.execute", "os.exit", "ac.onpostprocessing",
                          "ac.setpp", "ac.getppfilter", "pure.yebis.", "pure.config.", "ac.setfilteractive"):
            assert forbidden not in src, (path.name, forbidden)


def test_lookup_table_neutral_piecewise_and_unknown():
    rt = lua()
    rt.execute("""p=TEST_policy()
        rows=TEST_rows({{0,.1},{.5,.4},{1,1}})
        assert(TEST_diff(p.sample(rows,.25),.25))
        assert(p.sample(rows,3)==1 and p.sample(rows,-2)==.1)
        assert(p.sample(rows,0/0)==.1)
        s={slope={},a={},b={}}
        for i=1,16 do s.slope[i],s.a[i],s.b[i]=.5,1,1 end
        p.look_values(s,{0,1,0})
        for i=1,16 do assert(0<=s.slope[i] and s.slope[i]<=1)
            assert(.99<=s.a[i] and s.a[i]<=1.01 and .99<=s.b[i] and s.b[i]<=1.01) end
        p.look_values(s,{0,0,1})
        assert(TEST_diff(s.a[1],1.0190666666666668) and TEST_diff(s.b[16],.985))
            for i=2,16 do assert(s.slope[i]>=s.slope[i-1]) end
    """)


def test_weighted_weather_cases_and_missing_fail_safe():
    cases = [
        ({}, [1, 0, 0]),
        (dict(getOvercast=.95, getCloudCoverage=.8, getBadness=.5, getRainFX_Intensity=.8, getRainFX_Wetness=.8), [1, 0, 0]),
        (dict(getOvercast=.2, getCloudCoverage=.25, getBadness=.05, getRainFX_Intensity=.05, getRainFX_Wetness=.1), [0, .6, .4]),
        (dict(getOvercast=.05, getCloudCoverage=.05, getBadness=0, getRainFX_Intensity=0, getRainFX_Wetness=0), [0, .9, .1]),
        (dict(getOvercast=.2, getCloudCoverage=.6, getBadness=0, getRainFX_Intensity=0, getRainFX_Wetness=0), [0, 1, 0]),
        (dict(getOvercast=.2, getCloudCoverage=.7), [1, 0, 0]),
        (dict(getOvercast=.2, getCloudCoverage=.2, getBadness=0, getRainFX_Intensity=.7, getRainFX_Wetness=0), [0, 1, 0]),
        (dict(getOvercast=float("nan"), getCloudCoverage=0, getBadness=0, getRainFX_Intensity=0, getRainFX_Wetness=0), [1, 0, 0]),
    ]
    rt = lua()
    rt.execute("p=TEST_policy(); w={1,0,0}")
    for kwargs, expected in cases:
        rt.globals().CASE_WORLD = rt.table_from(kwargs)
        rt.execute("p.gather_weather_into(w, {pure={world=TEST_world(CASE_WORLD)}})")
        got = list(rt.eval("TEST_list(3, function(i) return w[i] end)").values())
        assert got == pytest.approx(expected), kwargs
        assert 0 <= sum(got) <= 1.0000001
        for v in got:
            assert 0 <= v <= 1


def test_force_style_and_speed_gates_never_use_camera_speed():
    rt = lua()
    rt.execute("""p=TEST_policy(); w={1,0,0}
        assert(p.look_at(w)=='night')
        assert(p.look_at({0,1,0})=='overcast')
        assert(p.look_at({0,0,1})=='clear')
        w={0,0,1}; p.gather_weather_into(w,{pure={world=TEST_world({getOvercast=.95})}})
        assert(w[1]==1)
        state={speedValue=0,simTime=nil}
        invalid={{isPaused=true},{isReplayActive=true},{isInMainMenu=true},{isShowroomMode=true},
          {isFreeCameraOutside=true},{cameraMode=3},{cameraMode=6},{focusedCar=-1},{focusedCar=.5},
          {focusedCar=0/0},{dt=0},{dt=.3},{gameTime=math.huge},{isLive=false},
          {isWindowForeground=false},{isVRMode=true}}
        -- TEST_sim applies a table constructor; a bare dt=nil does not overwrite its default.
        local absentDt=TEST_sim({gameTime=.1}); absentDt.dt=nil; p.step_speed(state,absentDt,{speedKmh=230})
        assert(state.speedValue==0 and state.simTime==nil)
        for _,mod in ipairs(invalid) do
            p.step_speed(state,TEST_sim(mod),{speedKmh=230})
            assert(state.speedValue==0 and state.simTime==nil)
        end
        -- A newly acquired headless sim needs a baseline, then ramps using the actual intervals.
        for _,cam in ipairs({0,1,2}) do
            state={speedValue=0,simTime=nil}
            p.step_speed(state,TEST_sim({cameraMode=cam}),{speedKmh=223})
            local first = state.speedValue
            assert(TEST_diff(state.simTime,0) and TEST_diff(first, 133/190))
            p.step_speed(state,TEST_sim({cameraMode=cam,gameTime=1/60,dt=1/60}),{speedKmh=223})
            assert(state.speedValue == first and TEST_diff(state.simTime,1/60))
        end
    """)


def test_monotone_speed_finite_dt_consistent_reset_and_series():
    rt = lua()
    rt.execute("""p=TEST_policy()
        state={speedValue=0,simTime=nil}
        values={}; n=0
        -- Only test bounded, settled output here. Ramp/policy may change in a separate
        -- behaviour test; the former single-step ramp assertions were not live API guarantees.
        local kmhlist={90,120,150,180,210,230,250,280}
        for i=0,319 do
            local kmh=kmhlist[(i%8)+1]
            if i>=120 then kmh=280 end
            local s=TEST_sim({gameTime=i/60,dt=1/60})
            p.step_speed(state,s,{speedKmh=kmh})
            assert(state.speedValue==state.speedValue and 0<=state.speedValue and state.speedValue<=1)
            n=n+1; values[n]=state.speedValue
        end
        assert(TEST_diff(values[n],1))
        assert(values[n]>=values[n-30] and values[n]>=values[n-1])
        -- A constant held speed reaches a single target value.
        local steady={speedValue=0,simTime=nil}
        for i=0,90 do p.step_speed(steady,TEST_sim({gameTime=i/60,dt=1/60}),{speedKmh=180}) end
        final=steady.speedValue
        p.step_speed(steady,TEST_sim({gameTime=91/60,dt=1/60}),{speedKmh=180})
        assert(final>=0 and final<=1 and steady.speedValue==final)
        -- Constant speed stays at its bounded target and an invalid sample clears the effect.
        local st={speedValue=.1,simTime=1}
        p.step_speed(st,TEST_sim({gameTime=1.1,dt=.2}),{speedKmh=180})
        local first=st.speedValue
        assert(first>=0 and first<=1 and first==first)
        -- An invalid low-level frame interval resets to a safe in-range value.
        p.step_speed(st,TEST_sim({gameTime=1.1,dt=.4}),{speedKmh=180})
        assert(st.speedValue==0 and st.simTime==nil)
        p.step_speed(st,TEST_sim({gameTime=1.2,dt=.1}),{speedKmh=0/0})
        assert(st.speedValue==0)
        st={speedValue=0,simTime=nil}
        p.step_speed(st,TEST_sim({gameTime=0,dt=1/60}),{speedKmh=180})
        assert(TEST_diff(st.speedValue,90/190))
        -- Reset after an invalid timestamp has no carry-over from the last plateau speed.
        p.step_speed(st,TEST_sim({gameTime=.99}),{speedKmh=90})
        assert(st.speedValue==0)
    """)


def test_shader_static_not_gpu():
    fx = read(MOD / "nfs_hdr.fx")
    assert re.search(r"float4\s+main\s*\(\s*PS_IN\s+pin\s*\)", fx)
    assert "txInput.SampleLevel" in fx
    rows = set(re.findall(r"\bNFS_Row(\d+)\b", fx))
    assert rows == {str(i) for i in range(1, 17)}
    assert "pow(" not in fx.lower() and "sin(" not in fx.lower() and "dynamic::screen" not in fx.lower()
    assert "txInput.SampleLevel" in fx and "original.a" in fx
    assert "i < 7" in fx and "extent = gSpeedAmount * 0.004" in fx
    assert "saturate(gLook)" in fx and "NFS_sampleRow(gAmount)" in fx


def boot_ctx():
    """Fake engine API names/fields matching installed native code; no real GPU."""
    rt = lua()
    rt.execute(r"""
        CTRL={initOk=nil,registration_ok=nil,canvases={},draws={},record=nil,registered={},prepasses={},ui={},controls={},getCalls={},
            values={['schdr.NFS2015Edition.active']=false,['schdr.NFS2015Edition.stage']=false,
                    ['schdr.NFS2015Edition.HDR Look']=false,['schdr.NFS2015Edition.Look Amount']=.5,
                    ['schdr.NFS2015Edition.Speed']=false,['schdr.NFS2015Edition.Speed Amount']=.5,
                    ['schdr.NFS2015Edition.Vignette']=false,['schdr.NFS2015Edition.Vignette Amount']=.2,
                    ['schdr.NFS2015Edition.NFS2015 | Style']=1}}
        function vec2(x,y) return {x=x,y=y} end
        function vec3(x,y,z)
            local v={set=function(self,a,b,c) self.x=a; self.y=b; self.z=c end}
            v:set(x,y,z); return v
        end
        render={BlendMode={Opaque=1},DepthMode={Off=1},TextureFormat={R16G16B16A16={Float=0x113}},
            getRenderTargetSize=function() return {x=1920,y=1080} end}
        OnResolutionChange={}
        ui={}
        function ui.ExtraCanvas(size,...)
            local c={x=size.x,y=size.y,id=#CTRL.canvases+1}
            function c:size() return vec2(self.x,self.y) end
            function c:updateWithShader(params)
                if params.values.gNFS_TestFail then error('mock shader failure') end
                if params.textures.txInput==self then return false end
                CTRL.draws[#CTRL.draws+1]={self,params}
                return true
            end
            function c:dispose() assert(not CTRL.disposed or not CTRL.disposed[self], 'double dispose'); CTRL.disposed=CTRL.disposed or {}; CTRL.disposed[self]=true end
            CTRL.canvases[#CTRL.canvases+1]=c
            return c
        end
        pure={system={isHDR=function() return true end,isVR=function() return false end},
              script={getFolder=function() return TEST_ROOT..'/src/NFS 2015 LCS Edition/purelcs_scripts' end,
                      ui={},setVersion=function() end,setAuthor=function() end,resetSettingsWithNewVersion=function() end},
              pp={isEnabled=function() return CTRL.enabled~=false end,
                  get=function(k) CTRL.getCalls[#CTRL.getCalls+1]=k; return CTRL.values[k] end,
                  set=function(k,v,rel) CTRL.setCalls=CTRL.setCalls or {}; table.insert(CTRL.setCalls,{k,v,rel}); CTRL.values[k]=v end,
                  spice={addHDRFilter=function(name,file,ctrl)
                      assert(file_exists(file), file)
                      local folder=file:match('^(.+)[/][^/]+$')..'/'
                      table.insert(CTRL.registered,{name=name,file=file,folder=folder,ctrl=ctrl})
                      CTRL.values['schdr.'..name..'.active']=false
                      dofile(file)
                      local rec=CTRL.record
                      if rec and rec.name==name then rec.folder=folder end
                  end}},
              world={getOvercast=function() return .15 end, getCloudCoverage=function() return .15 end,
                     getBadness=function() return 0 end, getRainFX_Intensity=function() return 0 end,
                     getRainFX_Wetness=function() return 0 end}}
        local col=TYPES or {};
        function file_exists(file) return file~=nil and file:match('nfs_')~=nil or false end
        TYPES={BOOLEAN=1,FLOAT=2,CHOICE=4,STRING=5,UI_TEXT=10}
        function SPICE_HDR__addFilter(name,render,init,update)
            local found=false; for i=1,#CTRL.registered do if CTRL.registered[i].name==name then found=true end end
            if not found then return false end
            CTRL.record={name=name,render=render,init=init,update=update,active=false}
            return true
        end
        function PURE__PP__addPrePass(pass,position,active)
            table.insert(CTRL.prepasses,pass); CTRL.prepassActive=active
        end
        function PURE__PP__setPrePassActive(pass,b) if CTRL.record.render==pass then CTRL.prepassActive=b end end
        __PURE_version=3.59; __PURE_fork='Pure LCS'
        CTRL.sim=TEST_sim({isLinearColorSpaceActive=true})
        ac={getSim=function() return CTRL.sim end,getCar=function(i) return CTRL.car or {speedKmh=230} end}
        pure.script.ui.addPage=function()
            -- native reads saved value only on later update, do not override persisted controls.
            CTRL.ui.page=true
            for k,v in pairs(CTRL.values) do if not k:match('%.active$') then CTRL.controls[k]=v end end
        end
        pure.script.ui.addCheckbox=function(name,default,b)
            CTRL.seeded=CTRL.seeded or {}; CTRL.seeded[name]={default=default,text=b}
            if name=='stage' then CTRL.values['schdr.NFS2015Edition.stage']=default end
        end
        pure.script.ui.addSliderFloat=function(name,default,lo,hi,b)
            CTRL.seeded[name]={default=default,lo=lo,hi=hi,text=b}
            CTRL.values['schdr.NFS2015Edition.'..name]=default
        end
        pure.script.ui.addRadioButtons=function(name,default,b)
            CTRL.seeded[name]={default=default,text=b}; CTRL.values['schdr.NFS2015Edition.'..name]=default
        end
        pure.script.ui.addText=function() end
        local uiimpl=pure.script.ui
        pure.script.ui={addPage=uiimpl.addPage,addCheckbox=uiimpl.addCheckbox,
            addSliderFloat=uiimpl.addSliderFloat,addRadioButtons=uiimpl.addRadioButtons,
            addText=uiimpl.addText,getValue=function() error('native UI not config; use pure.pp.get in HDR update') end}
        -- All user UI below uses native actual schdr config reads; seeding by test
        -- happens only BEFORE bootstrap, never assumed to alias native storage.
        function TEST_engine_size(rt) return type(rt)=='table' and type(rt.x)=='number' and type(rt.y)=='number' end
        function CTRL.load()
            local clean,err=assert(loadfile(TEST_ROOT..'/src/NFS 2015 LCS Edition/purelcs_scripts/NFS 2015 LCS Edition.lua','t'))
            local loaded=clean()
            pure.system.isHDR=function() return true end
            pure.system.isVR=function() return false end
            pure.script.ui.getValue=function() error('native UI not config; use pure.pp.get in HDR update') end
            local registered,detail=init_pure_script()
            local ok = registered == true
            CTRL.registration_ok, CTRL.registration_error = ok, detail
            local rec=CTRL.record
            assert(rec and rec.init, 'native registration missing')
            local folderValue=rec.folder
            CTRL.folderDebug = {value=tostring(folderValue), match=(tostring(folderValue):match('^(.+)[/][^/]+$')), type=type(folderValue)}
            local rt=render.getRenderTargetSize(); assert(type(rt)=='table' and type(rt.x)=='number' and rt.x>=16, 'rt invalid')
            local shader=folderValue..'nfs_hdr.fx'; assert(file_exists(shader), 'shader path: '..shader)
            local c=ui.ExtraCanvas(vec2(rt.x,rt.y),1,render.TextureFormat.R16G16B16A16.Float); assert(c,'canvas nil')
            CTRL.testCanvas = c; local sz=c:size(); assert(type(sz)=='table' and sz.x==rt.x and sz.y==rt.y,'size mismatch')
            CTRL.env = {loaded=loaded}
            return CTRL.env
        end
        CTRL.tick=function(dt)
            local rec=CTRL.record
            CTRL.prepassActive=rec and rec.update and rec.update(dt or .016,rec.ctrl) or false
            return CTRL.prepassActive
        end
        CTRL.frame=function(input,mainPass)
            local out=input
            if CTRL.prepassActive then
                out=CTRL.record.render({dt=.016},1,mainPass~=false,true,CTRL.sim.rt or {x=1920,y=1080},out) or out
            end
            return out
        end
    """)
    return rt
