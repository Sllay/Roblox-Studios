-- Slime.io client: fixed angled 2.5D camera, lobby/HUD/death/shop UI,
-- pointer movement intent, sprite rendering with blob fallback.
-- All gameplay decisions are server-side; this script only sends intent.

local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RunService = game:GetService("RunService")
local UserInputService = game:GetService("UserInputService")
local TweenService = game:GetService("TweenService")

local player = Players.LocalPlayer
local gameFolder = ReplicatedStorage:WaitForChild("Game", 30)
assert(gameFolder, "Slime.io: ReplicatedStorage.Game missing")
local Config = require(gameFolder:WaitForChild("Config", 30))
local AssetResolver = require(gameFolder:WaitForChild("AssetResolver", 30))
-- Config ids are DECAL ids; resolve them to loadable textures up front.
-- Until a texture is resolved+preloaded, render loops below keep the
-- visible blob/emoji fallback -- never an invisible character/fruit.
AssetResolver.warm(Config.Assets.WalkSheetId)
AssetResolver.warm(Config.Assets.IdleSheetId)
for _, fruitSpriteId in Config.Assets.FruitSpriteIds do
	AssetResolver.warm(fruitSpriteId)
end
local remotes = gameFolder:WaitForChild("Remotes", 30)
assert(remotes, "Slime.io: Remotes missing (server did not start)")
local inputRemote = remotes:WaitForChild("Input", 30)
local stateRemote = remotes:WaitForChild("State", 30)
assert(inputRemote and stateRemote, "Slime.io: Input/State remotes missing")

local camera = workspace.CurrentCamera
camera.CameraType = Enum.CameraType.Scriptable
camera.FieldOfView = 55

local profile = { title = "Broto", bestMass = 0, skinId = "azul", ownedSkins = { azul = true }, paidRevivesLeft = 3 }
local playing = false
local ownMass = 0
local safeProtected = false
local safeSecondsLeft = 0

-- UI helpers --------------------------------------------------------------
local gui = Instance.new("ScreenGui")
gui.Name = "SlimeIO"
gui.ResetOnSpawn = false
gui.IgnoreGuiInset = true
gui.Parent = player:WaitForChild("PlayerGui")

local function label(parent, text, size, position, textSize, color)
	local l = Instance.new("TextLabel")
	l.Text = text
	l.Size = size
	l.Position = position
	l.BackgroundTransparency = 1
	l.Font = Enum.Font.FredokaOne
	l.TextSize = textSize
	l.TextColor3 = color or Color3.fromRGB(255, 255, 255)
	l.TextStrokeTransparency = 0.55
	l.Parent = parent
	return l
end

local function button(parent, text, size, position, color)
	local b = Instance.new("TextButton")
	b.Text = text
	b.Size = size
	b.Position = position
	b.BackgroundColor3 = color
	b.Font = Enum.Font.FredokaOne
	b.TextSize = 26
	b.TextColor3 = Color3.fromRGB(255, 255, 255)
	b.TextStrokeTransparency = 0.6
	b.AutoButtonColor = true
	local corner = Instance.new("UICorner")
	corner.CornerRadius = UDim.new(0, 18)
	corner.Parent = b
	local stroke = Instance.new("UIStroke")
	stroke.Thickness = 3
	stroke.Color = Color3.fromRGB(255, 255, 255)
	stroke.Transparency = 0.35
	stroke.Parent = b
	b.Parent = parent
	return b
end

local function panel(size, position)
	local frame = Instance.new("Frame")
	frame.Size = size
	frame.Position = position
	frame.BackgroundColor3 = Color3.fromRGB(28, 52, 40)
	frame.BackgroundTransparency = 0.18
	local corner = Instance.new("UICorner")
	corner.CornerRadius = UDim.new(0, 24)
	corner.Parent = frame
	frame.Parent = gui
	return frame
end

-- Lobby -------------------------------------------------------------------
local lobby = panel(UDim2.new(0, 460, 0, 430), UDim2.new(0.5, -230, 0.5, -215))
label(lobby, "🫧 Slime.io", UDim2.new(1, 0, 0, 70), UDim2.new(0, 0, 0, 8), 52, Color3.fromRGB(150, 225, 255))
label(lobby, "Coma frutas, cresça e devore os menores!", UDim2.new(1, 0, 0, 30), UDim2.new(0, 0, 0, 78), 19)
local lobbyTitle = label(lobby, "Título: Broto", UDim2.new(1, 0, 0, 30), UDim2.new(0, 0, 0, 108), 20, Color3.fromRGB(255, 225, 130))
local playButton = button(lobby, "▶  JOGAR", UDim2.new(0, 280, 0, 68), UDim2.new(0.5, -140, 0, 148), Color3.fromRGB(64, 190, 90))
label(lobby, "Skins", UDim2.new(1, 0, 0, 28), UDim2.new(0, 0, 0, 228), 22)
local refreshLobby -- forward declaration, assigned below
local lobbyFeedback = label(lobby, "", UDim2.new(1, -24, 0, 28), UDim2.new(0, 12, 1, -64), 17, Color3.fromRGB(255, 230, 140))
local skinRow = Instance.new("Frame")
skinRow.Size = UDim2.new(1, -24, 0, 92)
skinRow.Position = UDim2.new(0, 12, 0, 260)
skinRow.BackgroundTransparency = 1
skinRow.Parent = lobby
local skinLayout = Instance.new("UIGridLayout")
skinLayout.CellSize = UDim2.new(0, 58, 0, 88)
skinLayout.CellPadding = UDim2.new(0, 6, 0, 6)
skinLayout.HorizontalAlignment = Enum.HorizontalAlignment.Center
skinLayout.Parent = skinRow
local skinButtons = {}
for _, skin in Config.Skins do
	local holder = Instance.new("Frame")
	holder.BackgroundTransparency = 1
	holder.Parent = skinRow
	local b = button(holder, "🫧", UDim2.new(0, 54, 0, 54), UDim2.new(0, 2, 0, 0), skin.color)
	b.TextSize = 28
	local caption = label(holder, skin.name, UDim2.new(1, 0, 0, 30), UDim2.new(0, 0, 0, 56), 11)
	caption.TextWrapped = true
	skinButtons[skin.id] = { button = b, caption = caption, skin = skin }
	b.Activated:Connect(function()
		if profile.ownedSkins[skin.id] then
			profile.skinId = skin.id
			refreshLobby()
			lobbyFeedback.Text = "Skin equipada: " .. skin.name
		else
			lobbyFeedback.Text = skin.name .. " — R$ " .. skin.priceRobux
		end
		inputRemote:FireServer("SelectSkin", skin.id)
	end)
end
label(lobby, "Joystick/WASD: mover • Espaço: dividir • E: ejetar", UDim2.new(1, 0, 0, 26), UDim2.new(0, 0, 1, -34), 15)

refreshLobby = function()
	lobbyTitle.Text = string.format("Título: %s  •  Recorde: %d", profile.title, profile.bestMass)
	for id, entry in skinButtons do
		local owned = profile.ownedSkins[id] == true
		local selected = profile.skinId == id
		entry.caption.Text = if selected
			then entry.skin.name .. " ✓"
			elseif owned then entry.skin.name
			else string.format("%s\nR$ %d", entry.skin.name, entry.skin.priceRobux)
	end
end

-- HUD ---------------------------------------------------------------------
local hud = Instance.new("Frame")
hud.Size = UDim2.new(1, 0, 1, 0)
hud.BackgroundTransparency = 1
hud.Visible = false
hud.Parent = gui

local massLabel = label(hud, "Massa: 0", UDim2.new(0, 200, 0, 32), UDim2.new(0, 12, 1, -44), 20)
massLabel.TextXAlignment = Enum.TextXAlignment.Left
local safeLabel = label(hud, "", UDim2.new(0.5, 0, 0, 28), UDim2.new(0.25, 0, 0, 46), 16, Color3.fromRGB(170, 255, 190))
local eventLabel = label(hud, "", UDim2.new(0.6, 0, 0, 34), UDim2.new(0.2, 0, 0, 8), 22, Color3.fromRGB(255, 230, 140))

local board = panel(UDim2.new(0, 176, 0, 58), UDim2.new(1, -8, 0, 8))
board.AnchorPoint = Vector2.new(1, 0)
board.BackgroundTransparency = 0.38
board.Parent = hud
label(board, "🏆 Maiores", UDim2.new(1, 0, 0, 26), UDim2.new(0, 0, 0, 2), 17, Color3.fromRGB(255, 225, 130))
local boardRows = {}
for i = 1, 6 do
	local row = label(board, "", UDim2.new(1, -12, 0, 19), UDim2.new(0, 6, 0, 29 + (i - 1) * 19.5), 13.5)
	row.TextXAlignment = Enum.TextXAlignment.Left
	boardRows[i] = row
end

local splitButton = button(hud, "DIVIDIR", UDim2.new(0, 78, 0, 78), UDim2.new(1, -92, 1, -96), Color3.fromRGB(70, 150, 245))
splitButton.TextScaled = true
local splitCap = Instance.new("UITextSizeConstraint")
splitCap.MaxTextSize = 16
splitCap.MinTextSize = 10
splitCap.Parent = splitButton
local splitPad = Instance.new("UIPadding")
splitPad.PaddingLeft = UDim.new(0, 7)
splitPad.PaddingRight = UDim.new(0, 7)
splitPad.Parent = splitButton
local ejectButton = button(hud, "EJETAR", UDim2.new(0, 60, 0, 60), UDim2.new(1, -164, 1, -78), Color3.fromRGB(245, 170, 60))
ejectButton.TextScaled = true
local ejectCap = Instance.new("UITextSizeConstraint")
ejectCap.MaxTextSize = 14
ejectCap.MinTextSize = 9
ejectCap.Parent = ejectButton
local ejectPad = Instance.new("UIPadding")
ejectPad.PaddingLeft = UDim.new(0, 6)
ejectPad.PaddingRight = UDim.new(0, 6)
ejectPad.Parent = ejectButton
splitButton.Activated:Connect(function()
	inputRemote:FireServer("Split")
end)
ejectButton.Activated:Connect(function()
	inputRemote:FireServer("Eject")
end)

-- Death screen --------------------------------------------------------------
local death = panel(UDim2.new(0, 440, 0, 340), UDim2.new(0.5, -220, 0.5, -170))
death.Visible = false
label(death, "💀 Você foi devorado!", UDim2.new(1, 0, 0, 54), UDim2.new(0, 0, 0, 14), 34, Color3.fromRGB(255, 170, 170))
local deathInfo = label(death, "", UDim2.new(1, -24, 0, 64), UDim2.new(0, 12, 0, 72), 20)
deathInfo.TextWrapped = true
local reviveButton = button(death, "Reviver gigante", UDim2.new(0, 320, 0, 60), UDim2.new(0.5, -160, 0, 146), Color3.fromRGB(235, 175, 45))
local respawnButton = button(death, "Renascer do zero (grátis)", UDim2.new(0, 320, 0, 60), UDim2.new(0.5, -160, 0, 218), Color3.fromRGB(64, 190, 90))
respawnButton.TextSize = 21
reviveButton.Activated:Connect(function()
	inputRemote:FireServer("RespawnPaid")
end)
respawnButton.Activated:Connect(function()
	inputRemote:FireServer("RespawnFree")
end)

playButton.Activated:Connect(function()
	playButton.Text = "⏳ Entrando..."
	lobbyFeedback.Text = ""
	inputRemote:FireServer("Play")
	task.delay(2.5, function()
		if not playing then
			playButton.Text = "▶  JOGAR"
			lobbyFeedback.Text = "Sem resposta do servidor, toca de novo!"
		end
	end)
end)

-- Rendering slimes/fruits ---------------------------------------------------
local visuals = {} -- [Part] = { billboard, image, nameLabel }

local function directionRow(angle: number): number
	-- Sheet rows: N, NE, E, SE, S, SW, W, NW. The server sends
	-- DirAngle = atan2(dirY, dirX) with dirY = +Z (screen-down/south),
	-- so north (-Z) is -90 degrees, east (+X) is 0, south is +90.
	-- Sector centers: N=-90, NE=-45, E=0, SE=45, S=90, SW=135,
	-- W=180, NW=-135. (The old table was rotated one sector off.)
	local deg = math.deg(angle)
	return math.floor(((deg + 112.5) % 360) / 45)
end

-- Skin tint for the (blue) sprite: azul keeps the art untouched, other
-- skins blend toward white first so the cel shading/highlights survive
-- instead of turning into a flat dark silhouette.
local function skinTint(skinId: string): Color3
	if skinId == "azul" then
		return Color3.fromRGB(255, 255, 255)
	end
	local skin = Config.skinById(skinId)
	return skin.color:Lerp(Color3.fromRGB(255, 255, 255), 0.42)
end

local function ensureVisual(part: Part)
	if visuals[part] then
		return visuals[part]
	end
	local billboard = Instance.new("BillboardGui")
	billboard.Name = "SlimeVisual"
	billboard.AlwaysOnTop = false
	billboard.LightInfluence = 0
	billboard.Parent = part

	local image = Instance.new("ImageLabel")
	image.BackgroundTransparency = 1
	image.Size = UDim2.new(1, 0, 1, 0)
	image.Parent = billboard

	local face = Instance.new("TextLabel")
	face.Name = "Face"
	face.BackgroundTransparency = 1
	face.Size = UDim2.new(1, 0, 0.55, 0)
	face.Position = UDim2.new(0, 0, 0.22, 0)
	face.Font = Enum.Font.FredokaOne
	face.TextScaled = true
	face.Text = "• ᴗ •"
	face.TextColor3 = Color3.fromRGB(25, 35, 60)
	face.Parent = billboard

	local nameGui = Instance.new("BillboardGui")
	nameGui.Name = "NameTag"
	nameGui.AlwaysOnTop = true
	nameGui.LightInfluence = 0
	nameGui.Size = UDim2.new(11, 0, 3.4, 0) -- studs, scales with distance
	nameGui.Parent = part
	local nameLabel = Instance.new("TextLabel")
	nameLabel.BackgroundTransparency = 1
	nameLabel.Size = UDim2.new(1, 0, 1, 0)
	nameLabel.Font = Enum.Font.FredokaOne
	nameLabel.TextScaled = true
	nameLabel.TextColor3 = Color3.fromRGB(255, 255, 255)
	nameLabel.TextStrokeTransparency = 0.35
	nameLabel.Parent = nameGui

	-- Soft blob shadow.
	local shadow = Instance.new("Part")
	shadow.Name = "BlobShadow"
	shadow.Shape = Enum.PartType.Cylinder
	shadow.Material = Enum.Material.SmoothPlastic
	shadow.Color = Color3.fromRGB(30, 60, 35)
	shadow.Transparency = 0.55
	shadow.Anchored = true
	shadow.CanCollide = false
	shadow.CanQuery = false
	shadow.CanTouch = false
	shadow.Parent = workspace

	local visual = {
		billboard = billboard,
		image = image,
		face = face,
		nameGui = nameGui,
		nameLabel = nameLabel,
		shadow = shadow,
		bornAt = os.clock(),
	}
	visuals[part] = visual
	part.AncestryChanged:Connect(function(_, parent)
		if not parent then
			shadow:Destroy()
			visuals[part] = nil
		end
	end)
	return visual
end

local fruitVisuals = {}
local function ensureFruitVisual(part: Part)
	if fruitVisuals[part] then
		return
	end
	local billboard = Instance.new("BillboardGui")
	billboard.AlwaysOnTop = false
	billboard.LightInfluence = 0
	-- Studs, ~1/3-1/2 of the starting slime diameter for common fruit
	-- (was pellet*1.55 = tiny specks at phone zoom).
	local size = math.clamp(part.Size.X * 2.4, 4.2, 7)
	billboard.Size = UDim2.new(size, 0, size, 0)
	billboard.StudsOffset = Vector3.new(0, 0.4, 0)
	billboard.Parent = part
	local fruitId = tostring(part:GetAttribute("FruitId") or "")
	local spriteId = Config.Assets.FruitSpriteIds[fruitId] or 0
	-- Emoji + pellet stay VISIBLE until the sprite texture is resolved
	-- and preloaded; a decal id drawn directly is blank (invisible
	-- fruit). Only a proven-loaded texture hides the fallback.
	local emoji = Instance.new("TextLabel")
	emoji.BackgroundTransparency = 1
	emoji.Size = UDim2.new(1, 0, 1, 0)
	emoji.Font = Enum.Font.FredokaOne
	emoji.TextScaled = true
	emoji.Text = tostring(part:GetAttribute("Emoji") or "🍓")
	emoji.Parent = billboard
	local image = Instance.new("ImageLabel")
	image.BackgroundTransparency = 1
	image.Size = UDim2.new(1, 0, 1, 0)
	image.Visible = false
	image.Parent = billboard
	part.Transparency = 0.25
	local visual = { billboard = billboard, image = image, emoji = emoji, part = part }
	fruitVisuals[part] = visual
	local function showSprite(texture)
		if not texture or not part.Parent then
			return -- failed/timed out: emoji fallback stays, permanently
		end
		image.Image = texture
		image.Visible = true
		emoji.Visible = false
		part.Transparency = 1
	end
	local readyTexture = AssetResolver.texture(spriteId)
	if readyTexture then
		showSprite(readyTexture)
	elseif spriteId > 0 then
		AssetResolver.resolve(spriteId, showSprite)
	end
	part.AncestryChanged:Connect(function(_, parent)
		if not parent then
			fruitVisuals[part] = nil
		end
	end)
end

-- Input: virtual joystick (touch/mouse drag, dynamic origin in the
-- left half) + WASD/arrow keys. No click/pointer-follow movement.
-- The vector sent is direction * magnitude (0..1); the server clamps
-- it and scales speed by magnitude. Screen up = north (-Z).
local JOY_DEAD_ZONE = 12 -- px
local JOY_RADIUS = 64 -- px of drag for full speed
local JOY_ZONE_FRACTION = 0.45 -- left part of the screen starts the stick

local joyBase = Instance.new("Frame")
joyBase.Name = "JoystickBase"
joyBase.AnchorPoint = Vector2.new(0.5, 0.5)
joyBase.Size = UDim2.new(0, JOY_RADIUS * 2, 0, JOY_RADIUS * 2)
joyBase.BackgroundColor3 = Color3.fromRGB(20, 40, 30)
joyBase.BackgroundTransparency = 0.55
joyBase.BorderSizePixel = 0
joyBase.Parent = hud
local joyBaseCorner = Instance.new("UICorner")
joyBaseCorner.CornerRadius = UDim.new(0.5, 0)
joyBaseCorner.Parent = joyBase
local joyBaseStroke = Instance.new("UIStroke")
joyBaseStroke.Thickness = 2
joyBaseStroke.Color = Color3.fromRGB(255, 255, 255)
joyBaseStroke.Transparency = 0.55
joyBaseStroke.Parent = joyBase
local joyKnob = Instance.new("Frame")
joyKnob.Name = "JoystickKnob"
joyKnob.AnchorPoint = Vector2.new(0.5, 0.5)
joyKnob.Size = UDim2.new(0, 56, 0, 56)
joyKnob.BackgroundColor3 = Color3.fromRGB(255, 255, 255)
joyKnob.BackgroundTransparency = 0.25
joyKnob.BorderSizePixel = 0
joyKnob.Parent = joyBase
local joyKnobCorner = Instance.new("UICorner")
joyKnobCorner.CornerRadius = UDim.new(0.5, 0)
joyKnobCorner.Parent = joyKnob

local joyOrigin = nil -- Vector2 screen px while dragging
local joyInput = nil -- InputObject owning the drag (touch or mouse)
local joyVector = Vector2.zero
local keysDown = {}
local moveVector = Vector2.zero
local sendClock = 0

local function joyRestPosition(): Vector2
	local viewport = camera.ViewportSize
	return Vector2.new(118, viewport.Y - 118)
end

local function refreshJoystick()
	if joyOrigin then
		joyBase.Position = UDim2.new(0, joyOrigin.X, 0, joyOrigin.Y)
		joyBase.BackgroundTransparency = 0.35
		local knobOffset = joyVector * JOY_RADIUS
		joyKnob.Position = UDim2.new(0.5, knobOffset.X, 0.5, knobOffset.Y)
	else
		local rest = joyRestPosition()
		joyBase.Position = UDim2.new(0, rest.X, 0, rest.Y)
		joyBase.BackgroundTransparency = 0.62
		joyKnob.Position = UDim2.new(0.5, 0, 0.5, 0)
	end
end

local function updateJoyVector(position: Vector3)
	local delta = Vector2.new(position.X, position.Y) - joyOrigin
	local dist = delta.Magnitude
	if dist <= JOY_DEAD_ZONE then
		joyVector = Vector2.zero
	else
		local magnitude = math.min((dist - JOY_DEAD_ZONE) / (JOY_RADIUS - JOY_DEAD_ZONE), 1)
		joyVector = delta.Unit * magnitude
	end
	refreshJoystick()
end

local function keyboardVector(): Vector2
	local x = (if keysDown[Enum.KeyCode.D] or keysDown[Enum.KeyCode.Right] then 1 else 0)
		- (if keysDown[Enum.KeyCode.A] or keysDown[Enum.KeyCode.Left] then 1 else 0)
	local y = (if keysDown[Enum.KeyCode.S] or keysDown[Enum.KeyCode.Down] then 1 else 0)
		- (if keysDown[Enum.KeyCode.W] or keysDown[Enum.KeyCode.Up] then 1 else 0)
	local v = Vector2.new(x, y)
	return if v.Magnitude > 0 then v.Unit else Vector2.zero
end

local MOVE_KEYS = {
	[Enum.KeyCode.W] = true, [Enum.KeyCode.A] = true,
	[Enum.KeyCode.S] = true, [Enum.KeyCode.D] = true,
	[Enum.KeyCode.Up] = true, [Enum.KeyCode.Down] = true,
	[Enum.KeyCode.Left] = true, [Enum.KeyCode.Right] = true,
}

UserInputService.InputBegan:Connect(function(input, processed)
	if input.UserInputType == Enum.UserInputType.Keyboard then
		if MOVE_KEYS[input.KeyCode] then
			keysDown[input.KeyCode] = true
		elseif not processed and playing then
			if input.KeyCode == Enum.KeyCode.Space then
				inputRemote:FireServer("Split")
			elseif input.KeyCode == Enum.KeyCode.E then
				inputRemote:FireServer("Eject")
			end
		end
		return
	end
	if processed or not playing or joyInput then
		return
	end
	local isTouch = input.UserInputType == Enum.UserInputType.Touch
	local isMouse = input.UserInputType == Enum.UserInputType.MouseButton1
	if not (isTouch or isMouse) then
		return
	end
	-- Dynamic origin: thumb lands anywhere in the left zone (the
	-- DIVIDIR/EJETAR buttons live bottom-right, clear of this).
	if input.Position.X > camera.ViewportSize.X * JOY_ZONE_FRACTION then
		return
	end
	joyInput = input
	joyOrigin = Vector2.new(input.Position.X, input.Position.Y)
	updateJoyVector(input.Position)
end)

UserInputService.InputChanged:Connect(function(input)
	if not joyInput then
		return
	end
	local isDrag = input == joyInput
		or (joyInput.UserInputType == Enum.UserInputType.MouseButton1
			and input.UserInputType == Enum.UserInputType.MouseMovement)
	if isDrag then
		updateJoyVector(input.Position)
	end
end)

UserInputService.InputEnded:Connect(function(input)
	if input.UserInputType == Enum.UserInputType.Keyboard then
		keysDown[input.KeyCode] = nil
		return
	end
	if input == joyInput then
		joyInput = nil
		joyOrigin = nil
		joyVector = Vector2.zero
		refreshJoystick()
		-- Stop now, don't wait for the next send tick.
		if playing then
			inputRemote:FireServer("Direction", { x = 0, y = 0 })
		end
	end
end)

refreshJoystick()

local lobbyAngle = 0

RunService.RenderStepped:Connect(function(dt)
	local slimesFolder = workspace:FindFirstChild("Slimes")
	local fruitsFolder = workspace:FindFirstChild("Fruits")
	if fruitsFolder then
		for _, part in fruitsFolder:GetChildren() do
			if part:IsA("Part") then
				ensureFruitVisual(part)
			end
		end
	end

	local ownCenter = nil
	ownMass = 0
	local now = os.clock()
	-- Largest body per player: only it carries the name/title tag, so a
	-- split player doesn't stack "Nome Título • N" over every body.
	local largestByOwner = {}
	local totalByOwner = {}
	if slimesFolder then
		for _, part in slimesFolder:GetChildren() do
			if part:IsA("Part") then
				local owner = part:GetAttribute("OwnerUserId")
				local m = tonumber(part:GetAttribute("Mass")) or 0
				if owner then
					totalByOwner[owner] = (totalByOwner[owner] or 0) + m
				end
				if owner and (not largestByOwner[owner] or m > largestByOwner[owner].mass) then
					largestByOwner[owner] = { part = part, mass = m }
				end
			end
		end
		for _, part in slimesFolder:GetChildren() do
			if not part:IsA("Part") then
				continue
			end
			local visual = ensureVisual(part)
			local mass = tonumber(part:GetAttribute("Mass")) or Config.StartMass
			local radius = Config.radiusForMass(mass)
			local moving = part:GetAttribute("Moving") == true
			local row = directionRow(tonumber(part:GetAttribute("DirAngle")) or 0)

			-- 2D sprite only when a sheet texture is RESOLVED + LOADED
			-- (Config ids are decal ids; drawn directly they are blank,
			-- and hiding the blob for a blank image = invisible slime).
			-- Until then -- or forever, if resolution fails/times out --
			-- the cute 3D blob + face stay visible. Either sheet alone
			-- is enough; prefer walk while moving, idle while still.
			local walkTexture = AssetResolver.texture(Config.Assets.WalkSheetId)
			local idleTexture = AssetResolver.texture(Config.Assets.IdleSheetId)
			local sheetTexture = if moving then (walkTexture or idleTexture) else (idleTexture or walkTexture)
			if sheetTexture then
				part.Transparency = 1
				visual.face.Visible = false
				visual.image.Visible = true
				local useWalk = sheetTexture == walkTexture and (moving or not idleTexture)
				local cell = if useWalk then Config.Assets.WalkCell else Config.Assets.IdleCell
				local frames = if useWalk then Config.Assets.WalkFrames else Config.Assets.IdleFrames
				-- Walk cycle 1.28s/16 frames; idle cycle 2.4s/6 frames.
				local frameTime = if useWalk then 0.08 else 0.4
				local frame = math.floor(now / frameTime) % frames
				visual.image.Image = sheetTexture
				visual.image.ImageRectSize = cell
				visual.image.ImageRectOffset = Vector2.new(frame * cell.X, row * cell.Y)
				visual.image.ImageColor3 = skinTint(tostring(part:GetAttribute("SkinId") or "azul"))
				local width = radius * 2.5
				visual.billboard.Size = UDim2.new(width, 0, width, 0)
				visual.billboard.StudsOffset = Vector3.new(0, radius * 0.55, 0)
			else
				part.Transparency = 0.08
				visual.image.Visible = false
				visual.face.Visible = true
				local width = radius * 2
				visual.billboard.Size = UDim2.new(width, 0, width, 0)
				visual.billboard.StudsOffset = Vector3.new(0, radius * 0.1, 0)
				-- Idle breathing squash on the blob itself.
				local breathe = 1 + math.sin(now * 2.6 + part.Position.X) * 0.035
				part.Size = Vector3.new(radius * 2 / breathe, radius * 1.5 * breathe, radius * 2 / breathe)
			end

			-- Split/spawn squash-stretch (tween poses from SlimeTweenAnim):
			-- land squash -> stretch -> settle, over ~0.45s.
			local age = now - visual.bornAt
			if age < 0.45 then
				local squashY
				if age < 0.12 then
					squashY = 1 - 0.22 * (age / 0.12)
				elseif age < 0.26 then
					squashY = 0.78 + 0.36 * ((age - 0.12) / 0.14)
				else
					squashY = 1.14 - 0.14 * ((age - 0.26) / 0.19)
				end
				local size = visual.billboard.Size
				visual.billboard.Size = UDim2.new(size.X.Scale / math.sqrt(squashY), 0,
					size.Y.Scale * squashY, 0)
			end

			local owner = part:GetAttribute("OwnerUserId")
			local isLargest = owner ~= nil and largestByOwner[owner] ~= nil
				and largestByOwner[owner].part == part
			if isLargest then
				-- Current-mass title (matches HUD), NOT the persistent
				-- record title in the Title attribute (lobby only).
				local totalMass = totalByOwner[owner] or mass
				visual.nameLabel.Text = string.format("%s\n%s • %d",
					tostring(part:GetAttribute("OwnerName") or ""),
					Config.titleForMass(totalMass),
					math.floor(totalMass))
				visual.nameLabel.TextTransparency = 0
				local tagWidth = math.max(10, radius * 2.4)
				visual.nameGui.Size = UDim2.new(tagWidth, 0, tagWidth * 0.31, 0)
				visual.nameGui.StudsOffset = Vector3.new(0, radius + 2.2, 0)
			else
				-- Split bodies: just the mass, small and faded.
				visual.nameLabel.Text = tostring(math.floor(mass))
				visual.nameLabel.TextTransparency = 0.3
				local tagWidth = math.max(4.5, radius * 1.1)
				visual.nameGui.Size = UDim2.new(tagWidth, 0, tagWidth * 0.42, 0)
				visual.nameGui.StudsOffset = Vector3.new(0, radius + 1.4, 0)
			end

			local shadow = visual.shadow
			shadow.Size = Vector3.new(0.18, radius * 1.9, radius * 1.9)
			shadow.CFrame = CFrame.new(part.Position.X, 0.32, part.Position.Z) * CFrame.Angles(0, 0, math.rad(90))

			if part:GetAttribute("OwnerUserId") == player.UserId then
				ownMass += mass
				if not ownCenter then
					ownCenter = part.Position
				else
					ownCenter = (ownCenter + part.Position) / 2
				end
			end
		end
	end

	if playing and ownCenter then
		local zoom = 52 + math.min(48, math.sqrt(ownMass) * 1.15)
		local target = Vector3.new(ownCenter.X, 0, ownCenter.Z)
		camera.CFrame = CFrame.lookAt(target + Vector3.new(0, zoom, zoom * 0.62), target)
		massLabel.Text = string.format("Massa: %d  •  %s", math.floor(ownMass), Config.titleForMass(ownMass))
		if safeProtected then
			safeLabel.Text = string.format("🌸 Bosque Seguro: protegido (%ds)", math.ceil(safeSecondsLeft))
		else
			safeLabel.Text = ""
		end
		-- Keyboard wins while a move key is held; otherwise joystick.
		local keys = keyboardVector()
		moveVector = if keys.Magnitude > 0 then keys else joyVector
		sendClock += dt
		if sendClock >= 0.08 then
			sendClock = 0
			inputRemote:FireServer("Direction", { x = moveVector.X, y = moveVector.Y })
		end
	else
		-- Lobby overlook: slow orbit above the clearing.
		lobbyAngle += dt * 0.05
		local center = Vector3.new(0, 0, 0)
		local camPos = center + Vector3.new(math.sin(lobbyAngle) * 230, 185, math.cos(lobbyAngle) * 230)
		camera.CFrame = CFrame.lookAt(camPos, center)
	end
end)

-- Server state ----------------------------------------------------------------
local eventTween = nil
stateRemote.OnClientEvent:Connect(function(kind, data)
	if kind == "Profile" and type(data) == "table" then
		profile = data
		refreshLobby()
	elseif kind == "Spawned" then
		playing = true
		playButton.Text = "▶  JOGAR"
		lobby.Visible = false
		death.Visible = false
		hud.Visible = true
	elseif kind == "Died" and type(data) == "table" then
		playing = false
		joyInput = nil
		joyOrigin = nil
		joyVector = Vector2.zero
		keysDown = {}
		refreshJoystick()
		hud.Visible = false
		death.Visible = true
		local left = tonumber(data.paidRevivesLeft) or 0
		deathInfo.Text = string.format("Massa final: %d  •  Título: %s%s",
			tonumber(data.mass) or 0,
			tostring(data.title or ""),
			if data.killer then "\nDevorado por " .. tostring(data.killer) else "")
		if left > 0 then
			reviveButton.Visible = true
			reviveButton.Text = string.format("Reviver gigante (%d/%d restantes)", left, Config.PaidReviveMaxPerMatch)
		else
			reviveButton.Visible = false
		end
	elseif kind == "Leaderboard" and type(data) == "table" then
		local shown = math.clamp(#data, 1, #boardRows)
		board.Size = UDim2.new(0, 176, 0, 36 + shown * 19.5)
		for i, rowLabel in boardRows do
			local row = data[i]
			rowLabel.Text = if row
				then string.format("%d. %s — %d", i, tostring(row.name), tonumber(row.mass) or 0)
				else ""
		end
	elseif kind == "Safe" and type(data) == "table" then
		safeProtected = data.protected == true
		safeSecondsLeft = tonumber(data.secondsLeft) or 0
	elseif kind == "Burst" and type(data) == "table" then
		-- Cheap local particle burst (eat / split / death).
		local holder = Instance.new("Part")
		holder.Anchored = true
		holder.CanCollide = false
		holder.CanQuery = false
		holder.CanTouch = false
		holder.Transparency = 1
		holder.Size = Vector3.new(1, 1, 1)
		holder.Position = Vector3.new(tonumber(data.x) or 0, tonumber(data.y) or 2, tonumber(data.z) or 0)
		holder.Parent = workspace
		local emitter = Instance.new("ParticleEmitter")
		emitter.Texture = "rbxasset://textures/particles/sparkles_main.dds"
		emitter.Rate = 0
		emitter.Lifetime = NumberRange.new(0.35, 0.7)
		emitter.Speed = NumberRange.new(6, 13)
		emitter.SpreadAngle = Vector2.new(180, 180)
		emitter.Size = NumberSequence.new(0.5)
		emitter.LightEmission = 0.7
		local colors = {
			gold = Color3.fromRGB(255, 215, 80),
			fruit = Color3.fromRGB(255, 160, 190),
			split = Color3.fromRGB(140, 210, 255),
			death = Color3.fromRGB(200, 200, 220),
		}
		emitter.Color = ColorSequence.new(colors[tostring(data.color)] or colors.fruit)
		emitter.Parent = holder
		emitter:Emit(if data.color == "death" then 42 else 16)
		task.delay(1, function()
			holder:Destroy()
		end)
	elseif kind == "TitleUnlocked" and type(data) == "table" then
		eventLabel.Text = "🏅 Novo título: " .. tostring(data.title)
	elseif kind == "Event" and type(data) == "table" then
		eventLabel.Text = tostring(data.text or "")
		if not playing then
			lobbyFeedback.Text = tostring(data.text or "")
		end
		eventLabel.TextTransparency = 0
		if eventTween then
			eventTween:Cancel()
		end
		eventTween = TweenService:Create(eventLabel, TweenInfo.new(1, Enum.EasingStyle.Sine, Enum.EasingDirection.In, 0, false, 3.5), {
			TextTransparency = 1,
		})
		eventTween:Play()
	end
end)

-- Fit lobby/death panels on small phone screens (430px tall panel on a
-- ~390px tall viewport was cut off in Badking's screenshot).
local lobbyScale = Instance.new("UIScale")
lobbyScale.Parent = lobby
local deathScale = Instance.new("UIScale")
deathScale.Parent = death
local function fitPanels()
	local viewport = camera.ViewportSize
	local scale = math.min(1, viewport.Y / 470, viewport.X / 520)
	lobbyScale.Scale = scale
	deathScale.Scale = scale
	refreshJoystick()
end
camera:GetPropertyChangedSignal("ViewportSize"):Connect(fitPanels)
fitPanels()

refreshLobby()
print("Slime.io client ready")
