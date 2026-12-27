-- Slime.io authoritative server simulation.
-- Client only sends intent (direction, split, eject, buttons). Mass,
-- eating, speed, titles and paid revives are decided here, never trusted
-- from the client.

local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RunService = game:GetService("RunService")
local DataStoreService = game:GetService("DataStoreService")
local MarketplaceService = game:GetService("MarketplaceService")

local Config = require(ReplicatedStorage:WaitForChild("Game"):WaitForChild("Config"))

local GameServer = {}

local rng = Random.new()
local store = nil
pcall(function()
	store = DataStoreService:GetDataStore("SlimeIO_v1")
end)

local slimesFolder = Instance.new("Folder")
slimesFolder.Name = "Slimes"
slimesFolder.Parent = workspace
local fruitsFolder = Instance.new("Folder")
fruitsFolder.Name = "Fruits"
fruitsFolder.Parent = workspace

local remotes = Instance.new("Folder")
remotes.Name = "Remotes"
remotes.Parent = ReplicatedStorage:WaitForChild("Game")
local inputRemote = Instance.new("RemoteEvent")
inputRemote.Name = "Input"
inputRemote.Parent = remotes
local stateRemote = Instance.new("RemoteEvent")
stateRemote.Name = "State"
stateRemote.Parent = remotes

type Cell = {
	part: Part,
	mass: number,
	boost: Vector3,
	mergeAt: number,
}
type PlayerState = {
	player: Player,
	alive: boolean,
	cells: { Cell },
	direction: Vector2,
	skinId: string,
	ownedSkins: { [string]: boolean },
	bestMass: number,
	title: string,
	deathMass: number,
	paidRevivesUsed: number, -- per match session, server-tracked
	pendingPaidRevive: boolean,
	lastSplitAt: number,
	lastEjectAt: number,
	safeSince: number,
}

local states: { [Player]: PlayerState } = {}
local fruits: { { part: Part, value: number, golden: boolean } } = {}
local speedEventEndsAt = 0

local function totalMass(state: PlayerState): number
	local sum = 0
	for _, cell in state.cells do
		sum += cell.mass
	end
	return sum
end

local function randomArenaPosition(margin: number): Vector3
	local angle = rng:NextNumber(0, math.pi * 2)
	local dist = math.sqrt(rng:NextNumber()) * (Config.ArenaRadius - margin)
	return Vector3.new(math.cos(angle) * dist, 0, math.sin(angle) * dist)
end

local function pickFruitDef()
	local totalWeight = 0
	for _, fruit in Config.Fruits do
		totalWeight += fruit.weight
	end
	local roll = rng:NextNumber(0, totalWeight)
	for _, fruit in Config.Fruits do
		roll -= fruit.weight
		if roll <= 0 then
			return fruit
		end
	end
	return Config.Fruits[1]
end

local function spawnFruit(def, position: Vector3?, golden: boolean?)
	local pos = position or randomArenaPosition(10)
	-- Fruit is scarce inside the safe grove so nobody camps and grows safe.
	if not golden and Vector3.new(pos.X, 0, pos.Z).Magnitude < Config.SafeZoneRadius then
		if rng:NextNumber() < 0.85 then
			pos = randomArenaPosition(10)
			if Vector3.new(pos.X, 0, pos.Z).Magnitude < Config.SafeZoneRadius then
				pos = Vector3.new(Config.SafeZoneRadius + 30, 0, 0)
			end
		end
	end
	local part = Instance.new("Part")
	part.Name = "Fruit"
	part.Shape = Enum.PartType.Ball
	local r = def.radius
	part.Size = Vector3.new(r * 2, r * 2, r * 2)
	part.Position = pos + Vector3.new(0, r + 0.4, 0)
	part.Color = def.color
	part.Material = if golden then Enum.Material.Neon else Enum.Material.SmoothPlastic
	part.Anchored = true
	part.CanCollide = false
	part.CanQuery = false
	part.CanTouch = false
	part:SetAttribute("Emoji", def.emoji)
	part:SetAttribute("FruitId", def.id)
	part:SetAttribute("Value", def.value)
	part:SetAttribute("Golden", golden == true)
	if golden then
		-- Golden apple sprite has no baked glow: sparkle + light in-game.
		local emitter = Instance.new("ParticleEmitter")
		emitter.Texture = "rbxasset://textures/particles/sparkles_main.dds"
		emitter.Rate = 26
		emitter.Lifetime = NumberRange.new(0.6, 1.1)
		emitter.Speed = NumberRange.new(2, 5)
		emitter.SpreadAngle = Vector2.new(180, 180)
		emitter.Size = NumberSequence.new(0.55)
		emitter.Color = ColorSequence.new(Color3.fromRGB(255, 215, 80))
		emitter.LightEmission = 1
		emitter.Parent = part
		local light = Instance.new("PointLight")
		light.Color = Color3.fromRGB(255, 205, 80)
		light.Brightness = 1.4
		light.Range = 20
		light.Parent = part
	end
	part.Parent = fruitsFolder
	table.insert(fruits, { part = part, value = def.value, golden = golden == true })
	return part
end

local function makeCellPart(state: PlayerState, position: Vector3, mass: number): Part
	local skin = Config.skinById(state.skinId)
	local part = Instance.new("Part")
	part.Name = "Slime"
	part.Shape = Enum.PartType.Ball
	part.Material = Enum.Material.SmoothPlastic
	part.Color = skin.color
	part.Transparency = 0.08
	part.Anchored = true
	part.CanCollide = false
	part.CanQuery = false
	part.CanTouch = false
	part:SetAttribute("OwnerUserId", state.player.UserId)
	part:SetAttribute("OwnerName", state.player.DisplayName)
	part:SetAttribute("Title", state.title)
	part:SetAttribute("SkinId", state.skinId)
	part:SetAttribute("Mass", mass)
	part:SetAttribute("DirAngle", 0)
	part:SetAttribute("Moving", false)
	local r = Config.radiusForMass(mass)
	part.Size = Vector3.new(r * 2, r * 1.5, r * 2)
	part.Position = position + Vector3.new(0, r * 0.72, 0)
	part.Parent = slimesFolder
	return part
end

local function sendProfile(state: PlayerState)
	stateRemote:FireClient(state.player, "Profile", {
		title = state.title,
		bestMass = math.floor(state.bestMass),
		skinId = state.skinId,
		ownedSkins = state.ownedSkins,
		paidRevivesLeft = Config.PaidReviveMaxPerMatch - state.paidRevivesUsed,
	})
end

local function saveProfile(state: PlayerState)
	if not store then
		return
	end
	local owned = {}
	for skinId in state.ownedSkins do
		table.insert(owned, skinId)
	end
	pcall(function()
		store:SetAsync("player_" .. state.player.UserId, {
			bestMass = state.bestMass,
			skinId = state.skinId,
			ownedSkins = owned,
		})
	end)
end

local function loadProfile(state: PlayerState)
	if store then
		local ok, data = pcall(function()
			return store:GetAsync("player_" .. state.player.UserId)
		end)
		if ok and type(data) == "table" then
			state.bestMass = tonumber(data.bestMass) or 0
			if type(data.skinId) == "string" then
				state.skinId = data.skinId
			end
			if type(data.ownedSkins) == "table" then
				for _, skinId in data.ownedSkins do
					if type(skinId) == "string" then
						state.ownedSkins[skinId] = true
					end
				end
			end
		end
	end
	state.ownedSkins.azul = true
	if not state.ownedSkins[state.skinId] then
		state.skinId = "azul"
	end
	state.title = Config.titleForMass(state.bestMass)
end

local function clearCells(state: PlayerState)
	for _, cell in state.cells do
		cell.part:Destroy()
	end
	table.clear(state.cells)
end

local function spawnPlayer(state: PlayerState, mass: number)
	clearCells(state)
	state.alive = true
	state.direction = Vector2.zero
	-- Spawn/respawn inside the safe grove.
	local angle = rng:NextNumber(0, math.pi * 2)
	local dist = math.sqrt(rng:NextNumber()) * (Config.SafeZoneRadius - 25)
	local pos = Vector3.new(math.cos(angle) * dist, 0, math.sin(angle) * dist)
	state.safeSince = os.clock()
	local part = makeCellPart(state, pos, mass)
	table.insert(state.cells, { part = part, mass = mass, boost = Vector3.zero, mergeAt = 0 })
	stateRemote:FireClient(state.player, "Spawned", { mass = math.floor(mass) })
end

local function killPlayer(state: PlayerState, killerName: string?)
	local mass = totalMass(state)
	if state.cells[1] then
		local pos = state.cells[1].part.Position
		stateRemote:FireAllClients("Burst", { x = pos.X, y = pos.Y, z = pos.Z, color = "death" })
	end
	state.deathMass = mass
	state.alive = false
	clearCells(state)
	if mass > state.bestMass then
		state.bestMass = mass
		state.title = Config.titleForMass(mass)
		saveProfile(state)
	end
	stateRemote:FireClient(state.player, "Died", {
		mass = math.floor(mass),
		killer = killerName,
		title = state.title,
		paidRevivesLeft = Config.PaidReviveMaxPerMatch - state.paidRevivesUsed,
		paidReviveProductId = Config.PaidRespawnProductId,
	})
	sendProfile(state)
end

local function announce(text: string)
	stateRemote:FireAllClients("Event", { text = text })
end

-- Random events -----------------------------------------------------------
local function runEvent()
	local roll = rng:NextInteger(1, 3)
	if roll == 1 then
		local center = randomArenaPosition(90)
		for _ = 1, Config.FruitRainCount do
			local angle = rng:NextNumber(0, math.pi * 2)
			local dist = math.sqrt(rng:NextNumber()) * 70
			local pos = center + Vector3.new(math.cos(angle) * dist, 0, math.sin(angle) * dist)
			if pos.Magnitude < Config.ArenaRadius - 8 then
				spawnFruit(pickFruitDef(), pos)
			end
		end
		announce("🍓 Chuva de Frutas!")
	elseif roll == 2 then
		spawnFruit(Config.GoldenFruit, randomArenaPosition(40), true)
		announce("⭐ Uma Fruta Dourada apareceu na clareira!")
	else
		speedEventEndsAt = os.clock() + Config.SpeedEventDuration
		announce("🍃 Brisa Veloz! Todo mundo mais rápido!")
	end
end

-- The avatar is unused (the slime is the character). Park it anchored,
-- invisible and unkillable far from the arena so it can never fall into
-- the void and death-loop behind the lobby.
local function hideCharacter(player: Player)
	local character = player.Character
	if not character then
		return
	end
	local root = character:FindFirstChild("HumanoidRootPart")
	if root and root:IsA("BasePart") then
		root.Anchored = true
		root.CFrame = CFrame.new(0, 120, Config.ArenaRadius + 160)
	end
	local humanoid = character:FindFirstChildOfClass("Humanoid")
	if humanoid then
		humanoid.BreakJointsOnDeath = false
		humanoid.MaxHealth = 100000
		humanoid.Health = 100000
		humanoid.WalkSpeed = 0
		humanoid.JumpPower = 0
		humanoid.PlatformStand = true
	end
	for _, descendant in character:GetDescendants() do
		if descendant:IsA("BasePart") then
			descendant.Transparency = 1
			descendant.CanCollide = false
			descendant.Anchored = true
		elseif descendant:IsA("Decal") then
			descendant.Transparency = 1
		end
	end
end

-- Idempotent per-player setup. Called from PlayerAdded, from start()
-- for players who joined before start() ran (arena build at boot), and
-- from the input handler as a last-resort guard.
local function ensureState(player: Player): PlayerState
	local existing = states[player]
	if existing then
		return existing
	end
	local state: PlayerState = {
		player = player,
		alive = false,
		cells = {},
		direction = Vector2.zero,
		skinId = "azul",
		ownedSkins = {},
		bestMass = 0,
		title = "Broto",
		deathMass = 0,
		paidRevivesUsed = 0,
		pendingPaidRevive = false,
		lastSplitAt = 0,
		lastEjectAt = 0,
		safeSince = 0,
	}
	states[player] = state
	loadProfile(state)
	player.CharacterAdded:Connect(function()
		hideCharacter(player)
	end)
	if player.Character then
		hideCharacter(player)
	end
	sendProfile(state)
	return state
end

-- Input -------------------------------------------------------------------
local function doSplit(state: PlayerState)
	if not state.alive or os.clock() - state.lastSplitAt < 0.35 then
		return
	end
	if #state.cells >= Config.MaxCells then
		return
	end
	state.lastSplitAt = os.clock()
	if state.cells[1] then
		local pos = state.cells[1].part.Position
		stateRemote:FireAllClients("Burst", { x = pos.X, y = pos.Y, z = pos.Z, color = "split" })
	end
	local dir = state.direction
	if dir.Magnitude < 0.1 then
		dir = Vector2.new(1, 0)
	end
	dir = dir.Unit
	local snapshot = table.clone(state.cells)
	for _, cell in snapshot do
		if #state.cells >= Config.MaxCells then
			break
		end
		if cell.mass >= Config.MinSplitMass then
			local half = cell.mass / 2
			cell.mass = half
			cell.mergeAt = os.clock() + Config.MergeDelaySeconds
			local pos = cell.part.Position + Vector3.new(dir.X, 0, dir.Y) * Config.radiusForMass(half)
			local part = makeCellPart(state, Vector3.new(pos.X, 0, pos.Z), half)
			table.insert(state.cells, {
				part = part,
				mass = half,
				boost = Vector3.new(dir.X, 0, dir.Y) * Config.SplitBoostSpeed,
				mergeAt = os.clock() + Config.MergeDelaySeconds,
			})
		end
	end
end

local function doEject(state: PlayerState)
	if not state.alive or os.clock() - state.lastEjectAt < 0.25 then
		return
	end
	state.lastEjectAt = os.clock()
	local dir = state.direction
	if dir.Magnitude < 0.1 then
		dir = Vector2.new(1, 0)
	end
	dir = dir.Unit
	-- Eject from the biggest cell.
	local biggest: Cell? = nil
	for _, cell in state.cells do
		if not biggest or cell.mass > biggest.mass then
			biggest = cell
		end
	end
	if biggest and biggest.mass >= Config.EjectMinMass then
		biggest.mass -= Config.EjectMass
		local pos = biggest.part.Position
			+ Vector3.new(dir.X, 0, dir.Y) * (Config.radiusForMass(biggest.mass) + 3)
		spawnFruit({
			id = "blob",
			name = "Geleia",
			emoji = "🫧",
			value = Config.EjectValue,
			color = Config.skinById(state.skinId).color,
			radius = 1.5,
		}, Vector3.new(pos.X, 0, pos.Z))
	end
end

inputRemote.OnServerEvent:Connect(function(player, action, data)
	if type(action) ~= "string" then
		return
	end
	-- Never drop input because PlayerAdded was missed (e.g. the player
	-- joined while the arena was still building at boot): create the
	-- state on demand instead of silently ignoring Play/skin taps.
	local state = ensureState(player)
	if action == "Direction" and type(data) == "table" then
		local x = math.clamp(tonumber(data.x) or 0, -1, 1)
		local y = math.clamp(tonumber(data.y) or 0, -1, 1)
		local dir = Vector2.new(x, y)
		state.direction = if dir.Magnitude > 1 then dir.Unit else dir
	elseif action == "Play" then
		if not state.alive then
			spawnPlayer(state, Config.StartMass)
		else
			stateRemote:FireClient(player, "Spawned", { mass = math.floor(totalMass(state)) })
		end
	elseif action == "Split" then
		doSplit(state)
	elseif action == "Eject" then
		doEject(state)
	elseif action == "RespawnFree" then
		if not state.alive then
			spawnPlayer(state, Config.StartMass)
		else
			stateRemote:FireClient(player, "Spawned", { mass = math.floor(totalMass(state)) })
		end
	elseif action == "RespawnPaid" then
		-- Revive at death size, max 3 per match session, server-tracked.
		if state.alive then
			return
		end
		if state.paidRevivesUsed >= Config.PaidReviveMaxPerMatch then
			stateRemote:FireClient(player, "Event", { text = "Revives pagos esgotados nesta partida (0/3)." })
			return
		end
		if Config.PaidRespawnProductId <= 0 then
			stateRemote:FireClient(player, "Event", { text = "Revive pago ainda não configurado." })
			return
		end
		MarketplaceService:PromptProductPurchase(player, Config.PaidRespawnProductId)
	elseif action == "SelectSkin" and type(data) == "string" then
		local skin = Config.skinById(data)
		if state.ownedSkins[skin.id] then
			state.skinId = skin.id
			for _, cell in state.cells do
				cell.part.Color = skin.color
				cell.part:SetAttribute("SkinId", skin.id)
			end
			saveProfile(state)
			sendProfile(state)
		elseif skin.productId > 0 then
			MarketplaceService:PromptProductPurchase(player, skin.productId)
		else
			stateRemote:FireClient(player, "Event", { text = "Skin ainda não está à venda." })
		end
	end
end)

MarketplaceService.ProcessReceipt = function(receipt)
	local player = Players:GetPlayerByUserId(receipt.PlayerId)
	if not player then
		return Enum.ProductPurchaseDecision.NotProcessedYet
	end
	local state = states[player]
	if not state then
		return Enum.ProductPurchaseDecision.NotProcessedYet
	end
	if receipt.ProductId == Config.PaidRespawnProductId and Config.PaidRespawnProductId > 0 then
		if state.alive or state.paidRevivesUsed >= Config.PaidReviveMaxPerMatch then
			return Enum.ProductPurchaseDecision.NotProcessedYet
		end
		state.paidRevivesUsed += 1
		spawnPlayer(state, math.max(state.deathMass, Config.StartMass))
		sendProfile(state)
		return Enum.ProductPurchaseDecision.PurchaseGranted
	end
	for _, skin in Config.Skins do
		if skin.productId > 0 and receipt.ProductId == skin.productId then
			state.ownedSkins[skin.id] = true
			state.skinId = skin.id
			saveProfile(state)
			sendProfile(state)
			return Enum.ProductPurchaseDecision.PurchaseGranted
		end
	end
	return Enum.ProductPurchaseDecision.NotProcessedYet
end

-- Simulation --------------------------------------------------------------
local function step(dt: number)
	local now = os.clock()
	local speedMultiplier = if now < speedEventEndsAt then Config.SpeedEventMultiplier else 1

	-- Move cells.
	for _, state in states do
		if not state.alive then
			continue
		end
		local dir = state.direction
		local moving = dir.Magnitude > 0.08
		for _, cell in state.cells do
			local speed = Config.speedForMass(cell.mass) * speedMultiplier
			local velocity = Vector3.new(dir.X, 0, dir.Y) * speed + cell.boost
			cell.boost *= math.max(0, 1 - dt * 2.6)
			local pos = cell.part.Position + velocity * dt
			local flat = Vector3.new(pos.X, 0, pos.Z)
			local maxDist = Config.ArenaRadius - Config.radiusForMass(cell.mass) * 0.4
			if flat.Magnitude > maxDist then
				flat = flat.Unit * maxDist
			end
			local r = Config.radiusForMass(cell.mass)
			cell.part.Size = Vector3.new(r * 2, r * 1.5, r * 2)
			cell.part.Position = Vector3.new(flat.X, r * 0.72, flat.Z)
			cell.part:SetAttribute("Mass", cell.mass)
			cell.part:SetAttribute("Moving", moving)
			if moving then
				cell.part:SetAttribute("DirAngle", math.atan2(dir.Y, dir.X))
			end
		end
		-- Own cells: separate before merge time, merge after.
		for i = 1, #state.cells do
			for j = i + 1, #state.cells do
				local a, b = state.cells[i], state.cells[j]
				local delta = b.part.Position - a.part.Position
				delta = Vector3.new(delta.X, 0, delta.Z)
				local dist = delta.Magnitude
				local ra, rb = Config.radiusForMass(a.mass), Config.radiusForMass(b.mass)
				if dist > 0.01 and dist < ra + rb then
					if now >= a.mergeAt and now >= b.mergeAt and dist < math.max(ra, rb) * 0.7 then
						a.mass += b.mass
						b.mass = 0
					else
						local push = delta.Unit * ((ra + rb - dist) / 2)
						a.part.Position -= push
						b.part.Position += push
					end
				end
			end
		end
		for i = #state.cells, 1, -1 do
			if state.cells[i].mass <= 0 then
				state.cells[i].part:Destroy()
				table.remove(state.cells, i)
			end
		end
	end

	-- Eat fruits.
	for _, state in states do
		if not state.alive then
			continue
		end
		for _, cell in state.cells do
			local r = Config.radiusForMass(cell.mass)
			for i = #fruits, 1, -1 do
				local fruit = fruits[i]
				local delta = fruit.part.Position - cell.part.Position
				if Vector3.new(delta.X, 0, delta.Z).Magnitude < r + 0.6 then
					cell.mass += fruit.value
					stateRemote:FireClient(state.player, "Burst", {
						x = fruit.part.Position.X, y = fruit.part.Position.Y, z = fruit.part.Position.Z,
						color = if fruit.golden then "gold" else "fruit",
					})
					fruit.part:Destroy()
					table.remove(fruits, i)
				end
			end
		end
	end
	while #fruits < Config.FruitTargetCount do
		spawnFruit(pickFruitDef())
	end

	-- Safe grove protection: below the mass threshold, inside the ring,
	-- and within the continuous time limit, a cell cannot be eaten.
	local function isProtected(state: PlayerState, cell: Cell): boolean
		if totalMass(state) >= Config.SafeMassThreshold then
			return false
		end
		local flat = Vector3.new(cell.part.Position.X, 0, cell.part.Position.Z)
		if flat.Magnitude > Config.SafeZoneRadius then
			return false
		end
		return now - state.safeSince < Config.SafeMaxSeconds
	end

	-- Eat other players' cells.
	local aliveStates = {}
	for _, state in states do
		if state.alive then
			table.insert(aliveStates, state)
		end
	end
	for _, attacker in aliveStates do
		for _, victim in aliveStates do
			if attacker == victim or not victim.alive then
				continue
			end
			for _, aCell in attacker.cells do
				local ra = Config.radiusForMass(aCell.mass)
				for vi = #victim.cells, 1, -1 do
					local vCell = victim.cells[vi]
					if aCell.mass >= vCell.mass * Config.EatRatio and not isProtected(victim, vCell) then
						local delta = vCell.part.Position - aCell.part.Position
						local dist = Vector3.new(delta.X, 0, delta.Z).Magnitude
						if dist < ra - Config.radiusForMass(vCell.mass) * 0.3 then
							aCell.mass += vCell.mass * Config.EatGainFactor
							vCell.part:Destroy()
							table.remove(victim.cells, vi)
						end
					end
				end
			end
			if victim.alive and #victim.cells == 0 then
				killPlayer(victim, attacker.player.DisplayName)
			end
		end
	end

	-- Safe timer resets once the player leaves the grove / outgrows it.
	for _, state in states do
		if state.alive then
			local inside = false
			for _, cell in state.cells do
				local flat = Vector3.new(cell.part.Position.X, 0, cell.part.Position.Z)
				if flat.Magnitude <= Config.SafeZoneRadius then
					inside = true
					break
				end
			end
			if not inside or totalMass(state) >= Config.SafeMassThreshold then
				state.safeSince = now
			end
		end
	end

	-- Titles by current mass.
	for _, state in states do
		if state.alive then
			local mass = totalMass(state)
			if mass > state.bestMass then
				state.bestMass = mass
				local newTitle = Config.titleForMass(mass)
				if newTitle ~= state.title then
					state.title = newTitle
					for _, cell in state.cells do
						cell.part:SetAttribute("Title", newTitle)
					end
					stateRemote:FireClient(state.player, "TitleUnlocked", { title = newTitle })
					saveProfile(state)
					sendProfile(state)
				end
			end
		end
	end
end

local leaderboardClock = 0
local function broadcastLeaderboard()
	local rows = {}
	for _, state in states do
		if state.alive then
			table.insert(rows, {
				name = state.player.DisplayName,
				mass = math.floor(totalMass(state)),
				title = state.title,
			})
		end
	end
	table.sort(rows, function(a, b)
		return a.mass > b.mass
	end)
	while #rows > 10 do
		table.remove(rows)
	end
	stateRemote:FireAllClients("Leaderboard", rows)
	for _, state in states do
		if state.alive then
			local protected = false
			if totalMass(state) < Config.SafeMassThreshold then
				for _, cell in state.cells do
					local flat = Vector3.new(cell.part.Position.X, 0, cell.part.Position.Z)
					if flat.Magnitude <= Config.SafeZoneRadius then
						protected = os.clock() - state.safeSince < Config.SafeMaxSeconds
						break
					end
				end
			end
			stateRemote:FireClient(state.player, "Safe", {
				protected = protected,
				secondsLeft = math.max(0, Config.SafeMaxSeconds - (os.clock() - state.safeSince)),
			})
		end
	end
end

function GameServer.start()
	-- No avatar gameplay: don't spawn characters at all. Anyone who
	-- already has one (joined during boot) gets it parked by
	-- hideCharacter via ensureState.
	Players.CharacterAutoLoads = false
	for _ = 1, Config.FruitTargetCount do
		spawnFruit(pickFruitDef())
	end

	Players.PlayerAdded:Connect(ensureState)
	-- Players who joined before start() ran (e.g. while ArenaBuilder
	-- was generating terrain) never fire PlayerAdded again: set them
	-- up now, otherwise their Play/skin taps are silently dropped and
	-- their avatar death-loops behind the lobby.
	for _, player in Players:GetPlayers() do
		ensureState(player)
	end

	Players.PlayerRemoving:Connect(function(player)
		local state = states[player]
		if state then
			saveProfile(state)
			clearCells(state)
			states[player] = nil
		end
	end)

	RunService.Heartbeat:Connect(function(dt)
		step(math.min(dt, 0.05))
		leaderboardClock += dt
		if leaderboardClock >= 0.5 then
			leaderboardClock = 0
			broadcastLeaderboard()
		end
	end)

	task.spawn(function()
		while true do
			task.wait(rng:NextNumber(Config.EventMinInterval, Config.EventMaxInterval))
			local anyAlive = false
			for _, state in states do
				if state.alive then
					anyAlive = true
					break
				end
			end
			if anyAlive then
				runEvent()
			end
		end
	end)

	print("Slime.io server ready")
end

return GameServer
