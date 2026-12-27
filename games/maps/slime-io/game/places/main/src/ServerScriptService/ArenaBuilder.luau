-- Builds the forest-clearing arena (clareira) deterministically in code.
-- Mobile-performant: anchored parts, shared materials, decor concentrated
-- at the edges so the play field stays readable and fruit/slimes pop.

local Lighting = game:GetService("Lighting")
local ReplicatedStorage = game:GetService("ReplicatedStorage")

local Config = require(ReplicatedStorage:WaitForChild("Game"):WaitForChild("Config"))

local ArenaBuilder = {}

local rng = Random.new(20261227) -- deterministic layout

local function part(parent, name, shape, size, position, color, material)
	local p = Instance.new("Part")
	p.Name = name
	p.Shape = shape
	p.Size = size
	p.Position = position
	p.Color = color
	p.Material = material or Enum.Material.SmoothPlastic
	p.Anchored = true
	p.CanCollide = false
	p.CanQuery = false
	p.CanTouch = false
	p.TopSurface = Enum.SurfaceType.Smooth
	p.BottomSurface = Enum.SurfaceType.Smooth
	p.Parent = parent
	return p
end

local function disc(parent, name, radius, height, position, color, material)
	-- Flat cylinder lying on the ground.
	local p = part(parent, name, Enum.PartType.Cylinder,
		Vector3.new(height, radius * 2, radius * 2), position, color, material)
	p.CFrame = CFrame.new(position) * CFrame.Angles(0, 0, math.rad(90))
	return p
end

local GRASS = Color3.fromRGB(96, 186, 92)
local GRASS_LIGHT = Color3.fromRGB(122, 204, 104)
local GRASS_DARK = Color3.fromRGB(74, 164, 80)
local DIRT = Color3.fromRGB(216, 190, 150)
local TRUNK = Color3.fromRGB(122, 84, 55)
local CANOPY = {
	Color3.fromRGB(64, 160, 74),
	Color3.fromRGB(84, 182, 86),
	Color3.fromRGB(52, 144, 70),
	Color3.fromRGB(110, 198, 96),
}
local FLOWER_COLORS = {
	Color3.fromRGB(245, 140, 180),
	Color3.fromRGB(250, 220, 110),
	Color3.fromRGB(200, 160, 245),
	Color3.fromRGB(250, 250, 250),
	Color3.fromRGB(245, 110, 110),
}

local function tree(parent, position, scale)
	local trunkH = 9 * scale
	part(parent, "Trunk", Enum.PartType.Cylinder,
		Vector3.new(trunkH, 2.2 * scale, 2.2 * scale),
		position + Vector3.new(0, trunkH / 2, 0), TRUNK, Enum.Material.Wood)
	local canopyColor = CANOPY[rng:NextInteger(1, #CANOPY)]
	local blobs = {
		{ offset = Vector3.new(0, trunkH + 4.5 * scale, 0), size = 11 },
		{ offset = Vector3.new(-3.4 * scale, trunkH + 2.6 * scale, 1.5 * scale), size = 7.5 },
		{ offset = Vector3.new(3.4 * scale, trunkH + 3.0 * scale, -1.2 * scale), size = 8 },
	}
	for _, blob in blobs do
		part(parent, "Canopy", Enum.PartType.Ball,
			Vector3.new(blob.size * scale, blob.size * 0.85 * scale, blob.size * scale),
			position + blob.offset, canopyColor, Enum.Material.Grass)
	end
end

local function flowerPatch(parent, center, radius, count)
	for _ = 1, count do
		local angle = rng:NextNumber(0, math.pi * 2)
		local dist = rng:NextNumber(0, radius)
		local pos = center + Vector3.new(math.cos(angle) * dist, 0.55, math.sin(angle) * dist)
		part(parent, "Flower", Enum.PartType.Ball, Vector3.new(0.9, 0.9, 0.9),
			pos, FLOWER_COLORS[rng:NextInteger(1, #FLOWER_COLORS)])
		part(parent, "Stem", Enum.PartType.Cylinder, Vector3.new(0.9, 0.22, 0.22),
			pos - Vector3.new(0, 0.45, 0), GRASS_DARK)
	end
end


-- Native voxel Terrain (4-stud grid, repo convention: WriteVoxelChannels).
-- Deterministic heightfield: flat playable meadow, dirt heart, pond with
-- Water + Sand shore, raised rim hills as the boundary. Generated at
-- server boot because this Place is fully Rojo-built; the repo terrain
-- pipeline (docs/TERRAIN_BUILDER.md) materializes into existing Places
-- via Open Cloud staging, which does not apply to a fresh full build.
local POND_CENTER = Vector3.new(Config.ArenaRadius * 0.62, 0, -Config.ArenaRadius * 0.58)

local function terrainHeight(x: number, z: number): number
	local dist = math.sqrt(x * x + z * z)
	local height = 0
	if dist > Config.ArenaRadius + 8 then
		local t = math.min((dist - Config.ArenaRadius - 8) / 52, 1)
		height = t * t * 22
		-- Gentle variation on the rim only; play field stays flat.
		height += math.sin(x * 0.045) * math.cos(z * 0.05) * 2.2 * t
	end
	local pondDist = (Vector3.new(x, 0, z) - POND_CENTER).Magnitude
	if pondDist < 34 then
		local t = pondDist / 34
		height = math.min(height, -7 * (1 - t * t))
	end
	return height
end

-- Writes the voxel terrain in x-strips so one bad strip cannot kill the
-- whole clearing, and yields between strips. Returns true only if every
-- strip landed. NOTE: liquid cells keep SolidMaterial = Air (the repo
-- terrain builder does the same); Enum.Material.Water is not a valid
-- solid material and made WriteVoxelChannels throw, which silently ate
-- the terrain AND every decor part after it (sky-blue screenshot).
local function buildTerrain(): boolean
	local terrain = workspace.Terrain
	terrain.WaterColor = Color3.fromRGB(70, 170, 220)
	terrain.WaterTransparency = 0.25
	terrain.WaterWaveSize = 0.12
	terrain.WaterWaveSpeed = 6

	local half = 320
	local minY, maxY = -24, 28
	local sizeY = (maxY - minY) / 4
	local sizeZ = (half * 2) / 4
	local stripColumns = 32 -- 128 studs per strip, 5 strips total
	local allOk = true

	for stripStart = 1, (half * 2) / 4, stripColumns do
		local stripEnd = math.min(stripStart + stripColumns - 1, (half * 2) / 4)
		local solid, liquid, materials = {}, {}, {}
		for ix = stripStart, stripEnd do
			local lx = ix - stripStart + 1
			solid[lx], liquid[lx], materials[lx] = {}, {}, {}
			local x = -half + (ix - 0.5) * 4
			for iz = 1, sizeZ do
				local z = -half + (iz - 0.5) * 4
				local height = terrainHeight(x, z)
				local dist = math.sqrt(x * x + z * z)
				local pondDist = (Vector3.new(x, 0, z) - POND_CENTER).Magnitude
				-- Material painting variation (deterministic value noise).
				local patch = math.sin(x * 0.11 + z * 0.07) * math.cos(z * 0.09 - x * 0.05)
				local topMaterial = Enum.Material.Grass
				if patch > 0.45 then
					topMaterial = Enum.Material.LeafyGrass
				end
				if dist < 54 then
					topMaterial = Enum.Material.Ground -- dirt heart / safe grove
				elseif pondDist < 40 then
					topMaterial = Enum.Material.Sand
				elseif height > 9 then
					topMaterial = Enum.Material.Rock
				elseif height > 3.5 and patch > 0.2 then
					topMaterial = Enum.Material.Rock
				end
				for iy = 1, sizeY do
					local y = minY + (iy - 0.5) * 4
					solid[lx][iy] = solid[lx][iy] or {}
					liquid[lx][iy] = liquid[lx][iy] or {}
					materials[lx][iy] = materials[lx][iy] or {}
					if y <= height then
						solid[lx][iy][iz] = if y > height - 4 then 0.85 else 1
						materials[lx][iy][iz] = if y > height - 4 then topMaterial else Enum.Material.Rock
					else
						solid[lx][iy][iz] = 0
						materials[lx][iy][iz] = Enum.Material.Air
					end
					-- Pond water: liquid occupancy up to y = -2. Solid
					-- material stays Air where there is only liquid.
					if pondDist < 32 and y > height and y <= -2 then
						liquid[lx][iy][iz] = 0.8
					else
						liquid[lx][iy][iz] = 0
					end
				end
			end
		end
		local region = Region3int16.new(
			Vector3int16.new(-half / 4 + stripStart - 1, minY / 4, -half / 4),
			Vector3int16.new(-half / 4 + stripEnd, maxY / 4, half / 4))
		local ok, err = pcall(function()
			terrain:WriteVoxelChannels(region, 4, {
				SolidOccupancy = solid,
				LiquidOccupancy = liquid,
				SolidMaterial = materials,
			})
		end)
		if not ok then
			allOk = false
			warn(string.format("Slime.io terrain strip %d-%d failed: %s", stripStart, stripEnd, tostring(err)))
		end
		task.wait()
	end
	return allOk
end

function ArenaBuilder.build()
	local radius = Config.ArenaRadius

	local arena = Instance.new("Folder")
	arena.Name = "Arena"
	arena.Parent = workspace

	-- Warm afternoon light, gentle fog/shadows.
	Lighting.ClockTime = 15.6
	Lighting.Brightness = 2.4
	Lighting.Ambient = Color3.fromRGB(140, 150, 130)
	Lighting.OutdoorAmbient = Color3.fromRGB(170, 185, 160)
	Lighting.FogColor = Color3.fromRGB(205, 230, 200)
	Lighting.FogStart = 420
	Lighting.FogEnd = 1100
	Lighting.ShadowSoftness = 0.35
	Lighting.GlobalShadows = true
	local atmosphere = Instance.new("Atmosphere")
	atmosphere.Density = 0.22
	atmosphere.Offset = 0.25
	atmosphere.Color = Color3.fromRGB(220, 240, 215)
	atmosphere.Decay = Color3.fromRGB(150, 190, 150)
	atmosphere.Parent = Lighting

	-- Pond rocks + flowers on the sand shore.
	local pondCenter = POND_CENTER
	for i = 1, 9 do
		local angle = (i / 9) * math.pi * 2 + rng:NextNumber(-0.15, 0.15)
		local pos = pondCenter + Vector3.new(math.cos(angle) * 38, 1.1, math.sin(angle) * 38)
		local s = rng:NextNumber(2.6, 4.6)
		part(arena, "PondRock", Enum.PartType.Ball, Vector3.new(s, s * 0.7, s * 0.85),
			pos, Color3.fromRGB(158, 160, 158), Enum.Material.Slate)
	end
	flowerPatch(arena, pondCenter + Vector3.new(-44, 0, 12), 12, 14)

	-- Boundary: ring of round trees + hedges just outside the play radius.
	local treeCount = 42
	for i = 1, treeCount do
		local angle = (i / treeCount) * math.pi * 2
		local dist = radius + rng:NextNumber(16, 34)
		local pos = Vector3.new(math.cos(angle) * dist, 0, math.sin(angle) * dist)
		pos = Vector3.new(pos.X, terrainHeight(pos.X, pos.Z) - 1, pos.Z)
		tree(arena, pos, rng:NextNumber(1.15, 1.7))
	end
	for i = 1, 56 do
		local angle = (i / 56) * math.pi * 2 + 0.05
		local dist = radius + 7
		local pos = Vector3.new(math.cos(angle) * dist, 2.4, math.sin(angle) * dist)
		local s = rng:NextNumber(6.5, 9)
		part(arena, "Hedge", Enum.PartType.Ball, Vector3.new(s, s * 0.72, s),
			pos, CANOPY[rng:NextInteger(1, #CANOPY)], Enum.Material.Grass)
	end
	-- A few inner trees near edges for depth (never blocking the center).
	for _ = 1, 7 do
		local angle = rng:NextNumber(0, math.pi * 2)
		local dist = rng:NextNumber(radius * 0.78, radius * 0.92)
		tree(arena, Vector3.new(math.cos(angle) * dist, 0, math.sin(angle) * dist), rng:NextNumber(0.8, 1.05))
	end

	-- Bushes, rocks, mushrooms, flower beds around the edges.
	for _ = 1, 34 do
		local angle = rng:NextNumber(0, math.pi * 2)
		local dist = rng:NextNumber(radius * 0.7, radius - 8)
		local pos = Vector3.new(math.cos(angle) * dist, 1.4, math.sin(angle) * dist)
		local s = rng:NextNumber(3.2, 5.6)
		part(arena, "Bush", Enum.PartType.Ball, Vector3.new(s, s * 0.68, s),
			pos, CANOPY[rng:NextInteger(1, #CANOPY)], Enum.Material.Grass)
	end
	for _ = 1, 18 do
		local angle = rng:NextNumber(0, math.pi * 2)
		local dist = rng:NextNumber(radius * 0.55, radius - 10)
		local pos = Vector3.new(math.cos(angle) * dist, 0.9, math.sin(angle) * dist)
		local s = rng:NextNumber(2.2, 4.2)
		part(arena, "Rock", Enum.PartType.Ball, Vector3.new(s, s * 0.62, s * 0.85),
			pos, Color3.fromRGB(165, 167, 163), Enum.Material.Slate)
	end
	for _ = 1, 12 do
		local angle = rng:NextNumber(0, math.pi * 2)
		local dist = rng:NextNumber(radius * 0.6, radius - 14)
		local pos = Vector3.new(math.cos(angle) * dist, 0, math.sin(angle) * dist)
		part(arena, "MushroomStem", Enum.PartType.Cylinder, Vector3.new(1.6, 0.9, 0.9),
			pos + Vector3.new(0, 0.8, 0), Color3.fromRGB(245, 238, 220))
		part(arena, "MushroomCap", Enum.PartType.Ball, Vector3.new(2.4, 1.5, 2.4),
			pos + Vector3.new(0, 1.8, 0), Color3.fromRGB(225, 80, 80))
	end
	for _ = 1, 16 do
		local angle = rng:NextNumber(0, math.pi * 2)
		local dist = rng:NextNumber(radius * 0.62, radius - 16)
		flowerPatch(arena, Vector3.new(math.cos(angle) * dist, 0, math.sin(angle) * dist),
			rng:NextNumber(7, 13), 12)
	end
	-- Sparse flowers across the meadow so the field is not bare.
	for _ = 1, 60 do
		local angle = rng:NextNumber(0, math.pi * 2)
		local dist = rng:NextNumber(20, radius - 12)
		local pos = Vector3.new(math.cos(angle) * dist, 0.5, math.sin(angle) * dist)
		part(arena, "Flower", Enum.PartType.Ball, Vector3.new(0.8, 0.8, 0.8),
			pos, FLOWER_COLORS[rng:NextInteger(1, #FLOWER_COLORS)])
	end

	-- Safe grove: glowing flower ring + sign so newbies read it instantly.
	local safeRadius = Config.SafeZoneRadius
	local ring = disc(arena, "SafeRing", safeRadius, 0.22, Vector3.new(0, 0.3, 0),
		Color3.fromRGB(170, 255, 190), Enum.Material.Neon)
	ring.Transparency = 0.82
	for i = 1, 64 do
		local angle = (i / 64) * math.pi * 2
		local pos = Vector3.new(math.cos(angle) * safeRadius, 0.8, math.sin(angle) * safeRadius)
		part(arena, "SafeFlower", Enum.PartType.Ball, Vector3.new(1.5, 1.5, 1.5),
			pos, FLOWER_COLORS[(i % #FLOWER_COLORS) + 1], Enum.Material.Neon)
	end
	local signPost = part(arena, "SafeSignPost", Enum.PartType.Cylinder,
		Vector3.new(7, 0.7, 0.7), Vector3.new(0, 3.5, safeRadius + 4), TRUNK, Enum.Material.Wood)
	signPost.CanQuery = false
	local sign = part(arena, "SafeSign", Enum.PartType.Block,
		Vector3.new(16, 5, 0.6), Vector3.new(0, 8.5, safeRadius + 4),
		Color3.fromRGB(255, 246, 220), Enum.Material.Wood)
	local signGui = Instance.new("BillboardGui")
	signGui.AlwaysOnTop = true
	signGui.LightInfluence = 0
	signGui.Size = UDim2.new(19, 0, 5.2, 0)
	signGui.StudsOffset = Vector3.new(0, 2, 0)
	signGui.Parent = sign
	local signLabel = Instance.new("TextLabel")
	signLabel.BackgroundTransparency = 1
	signLabel.Size = UDim2.new(1, 0, 1, 0)
	signLabel.Font = Enum.Font.FredokaOne
	signLabel.TextScaled = true
	signLabel.TextColor3 = Color3.fromRGB(46, 110, 60)
	signLabel.TextStrokeTransparency = 0.4
	signLabel.Text = "🌸 Bosque Seguro\nNovatos protegidos aqui"
	signLabel.Parent = signGui

	-- Native voxel Terrain meadow (grass, dirt heart, pond, rim hills),
	-- built LAST: decor above must survive even if a terrain strip fails.
	local terrainOk = false
	local ok, err = pcall(function()
		terrainOk = buildTerrain()
	end)
	if not ok then
		warn("Slime.io terrain build errored: " .. tostring(err))
	end
	if not terrainOk then
		warn("Slime.io terrain incomplete; laying fallback grass disc")
		disc(arena, "FallbackGround", radius + 90, 1, Vector3.new(0, -1.1, 0),
			GRASS, Enum.Material.Grass)
		disc(arena, "FallbackDirtHeart", 56, 1, Vector3.new(0, -0.9, 0),
			DIRT, Enum.Material.Ground)
	end

	return arena
end

return ArenaBuilder
