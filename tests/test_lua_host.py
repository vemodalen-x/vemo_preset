"""Execute production Lua using a simulated host. No installed Lightroom required."""

import json
import os
import shutil
from pathlib import Path

import pytest
from lupa.lua51 import LuaRuntime
from PIL import Image

from vemo.bridge import Bridge
from vemo.util import fingerprint

HOST = """
local photo={}
function photo:getRawMetadata(k)
    if k=="path" then return path end
    if k=="isVirtualCopy" then return isVirtual end
end
function photo:setRawMetadata(k,v) end
function photo:applyDevelopPreset(preset,plugin) edits=edits+1; self.develop=preset end
function photo:getDevelopSettings() return self.develop end
local cat={}
function cat:getPath() return "test catalog" end
function cat:getTargetPhotos() return {photo} end
function cat:getTargetPhoto() return photo end
function cat:findPhotoByPath(path) return photo end
function cat:withWriteAccessDo(label,fn) fn() end
function cat:createCollection() return {addPhotos=function()end} end
local tasks={startAsyncTask=function(fn)fn()end, pcall=pcall}
local fs={exists=exists,readFile=read,move=move,
fileAttributes=function(file) return {fileSize=size(file),fileModificationDate=mtime(file)} end,
files=function(dir)
    return coroutine.wrap(function()
        for file in list(dir):gmatch("[^|]+") do coroutine.yield(file) end
    end)
end}
local sdk={
    LrApplication={activeCatalog=function()return cat end,
        addDevelopPresetForPlugin=function(_,name,preset)return preset end,
        versionString=function()return "MOCK" end},
    LrTasks=tasks,LrFileUtils=fs,LrPathUtils={child=join,leafName=leaf},
    LrDialogs={confirm=function()return "ok" end, message=function()end},
    LrPrefs={prefsForPlugin=function()return {root=root} end},
    LrExportSession=function(arg)
        local s=arg.exportSettings
        local target=join(s.LR_export_destinationPathPrefix,s.LR_tokenCustomString..".jpg")
        return {renditions=function()
            return ipairs({{waitForRender=function() copy(path,target); return true,target end}})
        end}
    end
}
function import(name) return sdk[name] end
"""


@pytest.mark.parametrize("is_virtual,changed", [(True, False), (False, False), (True, True)])
def test_simulated_host(tmp_path, is_virtual, changed):
    original = tmp_path / "照片.jpg"
    Image.new("RGB", (50, 60)).save(original)
    before = fingerprint(original)
    q = Bridge(tmp_path)
    (tmp_path / "connection.json").write_text(json.dumps(dict(catalog="test catalog", protocol=1)))
    j = q.enqueue(original, before, dict(GrainAmount=8), "recipe")
    if changed:
        original.write_bytes(original.read_bytes() + b"replaced")
    at_start = fingerprint(original)
    lua = LuaRuntime(unpack_returned_tuples=True)
    # Lua 5.1 io.open may use the system ANSI code page on Windows. Use Python wrappers
    # for the host file operations, including UTF-8 test paths.
    for k, v in dict(
        path=str(original),
        root=str(tmp_path),
        isVirtual=is_virtual,
        edits=0,
        exists=os.path.exists,
        size=os.path.getsize,
        mtime=os.path.getmtime,
        join=os.path.join,
        leaf=os.path.basename,
        read=lambda path: Path(path).read_text(encoding="utf8"),
        list=lambda path: "|".join(str(f) for f in Path(path).iterdir()),
        move=lambda a, b: bool(Path(a).rename(b)),
        copy=shutil.copyfile,
    ).items():
        lua.globals()[k] = v
    lua.execute(HOST)
    lua.globals().jsonlib = lua.execute(Path("VemoBridge.lrplugin/json.lua").read_text(encoding="utf8"))
    lua.execute('package.loaded["json"]=jsonlib')
    plugin = lua.execute(Path("VemoBridge.lrplugin/Bridge.lua").read_text(encoding="utf8"))
    plugin.run("trial")
    plugin.run("trial")
    result = q.status(j)
    allowed = is_virtual and not changed
    assert result["status"] == ("ok" if allowed else "failed")
    assert lua.globals().edits == int(allowed)
    if allowed:
        assert result["params"]["GrainAmount"] == "已应用"
    assert fingerprint(original) == at_start
