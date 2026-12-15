local app = import "LrApplication"
local tasks = import "LrTasks"
local dialog = import "LrDialogs"
local fs = import "LrFileUtils"
local paths = import "LrPathUtils"
local session = import "LrExportSession"
local prefs = import "LrPrefs"
local json = require "json"
local M = {}
local function at(base, part, name)
    local path = paths.child(base, part)
    return name and paths.child(path, name) or path
end
local function write(path, data)
    local tmp = path .. ".tmp"
    local f = assert(io.open(tmp, "wb"))
    assert(f:write(json.encode(data)))
    f:close()
    if fs.exists(path) then fs.delete(path) end
    assert(fs.move(tmp, path))
end

function M.connect()
    local choice = dialog.runOpenPanel { title="选择 Vemo 任务目录", canChooseFiles=false,
        canChooseDirectories=true, allowsMultipleSelection=false }
    if not choice or not choice[1] then return end
    local root = choice[1]
    if not fs.exists(at(root,"inbox")) or not fs.exists(at(root,"out")) then
        dialog.message("请先在工作台中创建任务目录") return
    end
    prefs.prefsForPlugin().root = root
    write(at(root,"connection.json"), {protocol=1,catalog=app.activeCatalog():getPath(),
        connected=os.time(),plugin="1.1",version=app.versionString()})
    dialog.message("已连接 Vemo", "请选中需要处理的虚拟副本，再运行回传试片或处理待办。")
end

local limits = {
    Exposure2012={-5,5},Contrast2012={-100,100},Highlights2012={-100,100},
    Shadows2012={-100,100},Vibrance={-100,100},Saturation={-100,100},
    PostCropVignetteAmount={-100,100},GrainAmount={0,100},
    SplitToningHighlightHue={0,360},SplitToningHighlightSaturation={0,100},
    SplitToningShadowHue={0,360},SplitToningShadowSaturation={0,100}
}
local function photoFor(cat,job)
    assert(cat:getTargetPhoto(), "请先选择虚拟副本")
    local selected
    for _,photo in ipairs(cat:getTargetPhotos()) do
        if photo:getRawMetadata("path")==job.path and photo:getRawMetadata("isVirtualCopy") then
            assert(not selected, "同一照片请只选择一个虚拟副本")
            selected=photo
        end
    end
    if not selected then
        if not cat:findPhotoByPath(job.path) then
            if dialog.confirm("目录中没有此照片",job.path,"导入原片到目录","取消")=="ok" then
                cat:withWriteAccessDo("Vemo 导入",function() cat:addPhoto(job.path) end)
            end
        end
        error("请选中此文件的虚拟副本，然后重试")
    end
    return selected
end
local function sourceAttributes(j)
    if not j.sourceBytes then return end -- legacy queue, desktop still checks SHA-256
    local a=fs.fileAttributes(j.path)
    assert(a and a.fileSize==j.sourceBytes, "原片缺失或大小已变，请重新扫描并试片")
    return a.fileModificationDate
end
local function apply(cat,root,j,r)
    assert(j.protocol==1 and j.catalog==cat:getPath(),"目录或协议不符")
    assert(j.expires>=os.time() and not fs.exists(at(root,"cancel",j.id)),"任务已过期或取消")
    assert(j.output==j.id..".jpg" and not fs.exists(at(root,"out",j.output)),"输出已存在")
    assert(type(j.rating)=="number" and j.rating>=0 and j.rating<=5 and math.abs(j.pick)<=1,"标记无效")
    for key,value in pairs(j.settings) do
        local range=limits[key]
        assert(range and type(value)=="number" and value>=range[1] and value<=range[2],"不支持的参数")
        r.params[key]="需手动"
    end
    local modified=sourceAttributes(j)
    local p=photoFor(cat,j)
    assert(not fs.exists(at(root,"cancel",j.id)), "已取消")
    local preset=assert(app.addDevelopPresetForPlugin(_PLUGIN,"Vemo "..j.id,j.settings))
    cat:withWriteAccessDo("Vemo 虚拟副本调色",function()
        assert(p:getRawMetadata("isVirtualCopy") and p:getRawMetadata("path")==j.path)
        p:applyDevelopPreset(preset,_PLUGIN)
        if j.rating>0 then p:setRawMetadata("rating",j.rating) end
        local flagOk=pcall(function() if j.pick~=0 then p:setRawMetadata("pickStatus",j.pick) end end)
        r.params.pickStatus=flagOk and "已应用" or "需手动"
        cat:createCollection("Vemo Preset",nil,true):addPhotos({p})
    end)
    local actual=p:getDevelopSettings()
    for key,value in pairs(j.settings) do
        if type(actual[key])=="number" and math.abs(actual[key]-value)<0.01 then
            r.params[key]="已应用"
        end
    end
    local folder=at(root,"out")
    local export=session { photosToExport={p}, exportSettings={
        LR_export_destinationType="specificFolder", LR_export_destinationPathPrefix=folder,
        LR_export_useSubfolder=false, LR_format="JPEG", LR_jpeg_quality=0.95,
        LR_export_colorSpace="sRGB", LR_size_doConstrain=false,
        LR_collisionHandling="rename", LR_renamingTokensOn=true, LR_tokens="{{custom_token}}",
        LR_tokenCustomString=j.id, LR_extensionCase="lowercase",
        LR_removeLocationMetadata=true,LR_minimizeEmbeddedMetadata=true,
        LR_reimportExportedPhoto=false
    }}
    local result=at(folder,j.output)
    for _,rendition in export:renditions() do
        local success,file=rendition:waitForRender()
        assert(success,tostring(file))
        if file~=result and not fs.exists(result) then
            assert(paths.parent(file)==folder and fs.move(file,result))
        end
    end
    assert(fs.exists(result),"未找到导出的 JPEG")
    assert(sourceAttributes(j)==modified,"渲染期间原片已变，请重新试片")
    r.status="ok"
end
function M.run(operation)
    tasks.startAsyncTask(function()
        local root=prefs.prefsForPlugin().root
        if not root then dialog.message("请先运行检测连接") return end
        local cat=app.activeCatalog()
        local pending={}
        for file in fs.files(at(root,"inbox")) do
            local name=paths.leafName(file)
            local id=name:match("^([a-f0-9]+)%.json$")
            if id and #id==32 and not fs.exists(at(root,"done",name)) and not fs.exists(at(root,"cancel",id)) then
                local ok,j=pcall(function() return json.decode(fs.readFile(file)) end)
                if ok and j.id==id and j.operation==operation and j.catalog==cat:getPath() and j.expires>=os.time() then
                    pending[#pending+1]=j
                end
            end
        end
        if #pending==0 then dialog.message("当前目录没有有效任务") return end
        if dialog.confirm("处理 "..#pending.." 个任务？","这会改变选中的匹配虚拟副本的显影设置与星级，并导出 JPEG。请先保留已有编辑。","继续","取消")~="ok" then return end
        local count=0
        for _,j in ipairs(pending) do
            local name=j.id..".json"
            if fs.move(at(root,"inbox",name),at(root,"work",name)) then
                local r={id=j.id,protocol=1,catalog=j.catalog,recipe=j.recipe,photo=j.photo,params={},status="failed"}
                local ok,err=tasks.pcall(function() apply(cat,root,j,r) end)
                if not ok then r.message=tostring(err) else count=count+1 end
                write(at(root,"done",name),r)
            end
        end
        dialog.message("回传成功 "..count.." / "..#pending,"请回到 Vemo 刷新，查看参数与失败原因")
    end)
end
return M
