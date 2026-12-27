-- Resolves Creator Hub DECAL asset ids to usable image textures.
--
-- Config stores decal ids (what the Creator Hub shows after upload).
-- ImageLabel.Image = "rbxassetid://<decalId>" renders BLANK: a decal
-- asset wraps an underlying image/texture asset, and only that texture
-- id can be drawn. That blank image + a hidden blob fallback made the
-- character invisible (2026-12-27 phone test).
--
-- resolve(id, callback): async, cached per id, callback(textureOrNil)
-- fires exactly once. Resolution order:
--   1. MarketplaceService:GetProductInfo(id, Enum.InfoType.Asset)
--      -> IconImageAssetId, the underlying image id of the decal.
--   2. Server only: InsertService:LoadAsset(id), read Decal.Texture
--      from the loaded descendants.
--   3. game:GetObjects("rbxassetid://"..id), read Decal.Texture
--      (last resort; this alone failed for EVERY decal, including
--      approved ones with visible thumbnails, 2026-12-27 console).
--   4. The raw id itself, in case it already IS an image asset.
-- Each candidate must pass ContentProvider:PreloadAsync with
-- AssetFetchStatus.Success before it is handed out (moderation-pending
-- or broken assets fail there). Anything unresolved after ~10s reports
-- nil, and callers MUST keep their visible fallback (blob / emoji /
-- Part prop) in that case: never hide the fallback for an image that
-- has not loaded. The failure warn names every stage that was tried
-- and why it failed, so a console screenshot is diagnostic.

local ContentProvider = game:GetService("ContentProvider")
local MarketplaceService = game:GetService("MarketplaceService")
local RunService = game:GetService("RunService")

local AssetResolver = {}

local TIMEOUT = 10 -- seconds, resolution + preload combined

-- [id] = { state = "pending" | "ready" | "failed", texture = string?, waiters = {fn} }
local entries = {}

local function finish(entry, texture)
	if entry.state ~= "pending" then
		return
	end
	entry.state = if texture then "ready" else "failed"
	entry.texture = texture
	local waiters = entry.waiters
	entry.waiters = {}
	for _, waiter in waiters do
		task.spawn(waiter, texture)
	end
end

-- Run a yielding call in a thread, racing the shared deadline.
-- Returns ok, resultOrError; ok=false with result="timeout" on deadline.
local function callWithDeadline(deadline: number, fn: () -> any): (boolean, any)
	local done = false
	local ok = false
	local result = nil
	task.spawn(function()
		ok, result = pcall(fn)
		done = true
	end)
	while not done and os.clock() < deadline do
		task.wait(0.05)
	end
	if not done then
		return false, "timeout"
	end
	return ok, result
end

-- Preload one candidate content id. Returns true only on
-- AssetFetchStatus.Success; second return describes the failure.
local function preloadOk(contentId: string, deadline: number): (boolean, string?)
	local status: Enum.AssetFetchStatus? = nil
	local ok, err = callWithDeadline(deadline, function()
		ContentProvider:PreloadAsync({ contentId }, function(_, fetchStatus)
			status = fetchStatus
		end)
	end)
	if not ok then
		return false, "preload error: " .. tostring(err)
	end
	if status == Enum.AssetFetchStatus.Success then
		return true, nil
	end
	return false, "preload status " .. tostring(status)
end

local function runResolve(id: number, entry)
	local deadline = os.clock() + TIMEOUT
	-- { texture = string, source = string } in priority order.
	local candidates = {}
	local seen = {}
	local notes = {}

	local function addCandidate(texture: string?, source: string)
		if type(texture) == "string" and texture ~= "" and not seen[texture] then
			seen[texture] = true
			table.insert(candidates, { texture = texture, source = source })
		end
	end

	-- 1. MarketplaceService product info: IconImageAssetId is the
	-- underlying image asset of a decal.
	local infoOk, info = callWithDeadline(deadline, function()
		return MarketplaceService:GetProductInfo(id, Enum.InfoType.Asset)
	end)
	if infoOk and type(info) == "table" then
		local iconId = tonumber(info.IconImageAssetId) or 0
		if iconId > 0 then
			addCandidate("rbxassetid://" .. iconId, "productinfo icon " .. iconId)
		else
			table.insert(notes, "productinfo: no IconImageAssetId")
		end
	else
		table.insert(notes, "productinfo error: " .. tostring(info))
	end

	-- 2. Server only: InsertService:LoadAsset, find Decal.Texture.
	if RunService:IsServer() then
		local loadOk, model = callWithDeadline(deadline, function()
			return game:GetService("InsertService"):LoadAsset(id)
		end)
		if loadOk and model then
			for _, descendant in model:GetDescendants() do
				if descendant:IsA("Decal") or descendant:IsA("Texture") then
					addCandidate(descendant.Texture, "insertservice decal")
				end
			end
			model:Destroy()
			if #candidates == 0 then
				table.insert(notes, "insertservice: no Decal.Texture found")
			end
		else
			table.insert(notes, "insertservice error: " .. tostring(model))
		end
	end

	-- 3. GetObjects, last resort (failed for every decal on
	-- 2026-12-27, kept only in case it works for some asset kinds).
	local objectsOk, objects = callWithDeadline(deadline, function()
		return game:GetObjects("rbxassetid://" .. id)
	end)
	if objectsOk and type(objects) == "table" then
		for _, object in objects do
			if object:IsA("Decal") or object:IsA("Texture") then
				addCandidate(object.Texture, "getobjects decal")
			end
			object:Destroy()
		end
	else
		table.insert(notes, "getobjects error: " .. tostring(objects))
	end

	-- 4. The raw id itself, in case it is already an image asset.
	addCandidate("rbxassetid://" .. id, "raw id")

	for _, candidate in candidates do
		if os.clock() >= deadline then
			table.insert(notes, candidate.source .. ": skipped, deadline")
			break
		end
		local loaded, why = preloadOk(candidate.texture, deadline)
		if loaded then
			finish(entry, candidate.texture)
			return
		end
		table.insert(notes, candidate.source .. " (" .. candidate.texture .. "): " .. tostring(why))
	end
	warn(string.format(
		"Slime.io asset %d did not resolve/load; keeping visible fallback. Stages: %s",
		id, table.concat(notes, " | ")))
	finish(entry, nil)
end

-- Async resolve; callback(textureString) on success, callback(nil) on
-- failure/timeout. Safe to call repeatedly: cached, waiters deduped.
function AssetResolver.resolve(id: number, callback: (string?) -> ())
	if not id or id <= 0 then
		task.spawn(callback, nil)
		return
	end
	local entry = entries[id]
	if not entry then
		entry = { state = "pending", texture = nil, waiters = {} }
		entries[id] = entry
		task.spawn(runResolve, id, entry)
	end
	if entry.state == "ready" then
		task.spawn(callback, entry.texture)
	elseif entry.state == "failed" then
		task.spawn(callback, nil)
	else
		table.insert(entry.waiters, callback)
	end
end

-- Synchronous peek for render loops: texture string only when the
-- asset is resolved AND preloaded; nil while pending or failed.
function AssetResolver.texture(id: number): string?
	local entry = id and entries[id]
	if entry and entry.state == "ready" then
		return entry.texture
	end
	return nil
end

-- Kick off resolution without caring about the result (render loops
-- poll AssetResolver.texture).
function AssetResolver.warm(id: number)
	AssetResolver.resolve(id, function() end)
end

return AssetResolver
