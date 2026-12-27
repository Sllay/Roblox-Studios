-- Resolves Creator Hub DECAL asset ids to usable image textures.
--
-- Config stores decal ids (what the Creator Hub shows after upload).
-- ImageLabel.Image = "rbxassetid://<decalId>" renders BLANK: a decal
-- asset wraps an underlying image/texture asset, and only that texture
-- id can be drawn. That blank image + a hidden blob fallback made the
-- character invisible (2026-12-27 phone test).
--
-- resolve(id, callback): async, cached per id, callback(textureOrNil)
-- fires exactly once. Resolution = GetObjects the decal, read its
-- .Texture, then PreloadAsync to prove the texture actually loads
-- (moderation-pending or broken assets fail here). The raw id is also
-- tried as a candidate in case an id already IS an image asset.
-- Anything unresolved after ~10s reports nil, and callers MUST keep
-- their visible fallback (blob / emoji / Part prop) in that case:
-- never hide the fallback for an image that has not loaded.

local ContentProvider = game:GetService("ContentProvider")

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

-- Preload one candidate content id; returns true only on Success.
-- Races the shared deadline so a hung preload cannot stall forever.
local function preloadOk(contentId: string, deadline: number): boolean
	local done = false
	local success = false
	task.spawn(function()
		local ok = pcall(function()
			ContentProvider:PreloadAsync({ contentId }, function(_, status)
				if status == Enum.AssetFetchStatus.Success then
					success = true
				end
			end)
		end)
		if not ok then
			success = false
		end
		done = true
	end)
	while not done and os.clock() < deadline do
		task.wait(0.05)
	end
	return done and success
end

local function runResolve(id: number, entry)
	local deadline = os.clock() + TIMEOUT
	local candidates = {}

	-- Decal -> underlying texture id.
	local objects = nil
	local gotObjects = false
	task.spawn(function()
		local ok, result = pcall(function()
			return game:GetObjects("rbxassetid://" .. id)
		end)
		if ok then
			objects = result
		end
		gotObjects = true
	end)
	while not gotObjects and os.clock() < deadline do
		task.wait(0.05)
	end
	if objects then
		for _, object in objects do
			local texture = nil
			if object:IsA("Decal") or object:IsA("Texture") then
				texture = object.Texture
			end
			if type(texture) == "string" and texture ~= "" then
				table.insert(candidates, texture)
			end
			object:Destroy()
		end
	end

	-- Fallback candidate: the id itself, in case it is already an
	-- image asset id rather than a decal wrapper.
	table.insert(candidates, "rbxassetid://" .. id)

	for _, candidate in candidates do
		if os.clock() >= deadline then
			break
		end
		if preloadOk(candidate, deadline) then
			finish(entry, candidate)
			return
		end
	end
	warn(string.format(
		"Slime.io asset %d did not resolve/load (decal pending moderation?); keeping visible fallback", id))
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
