-- Slime.io shared configuration.
-- Asset/product ids are placeholders (0) until Badking uploads the sprite
-- sheets as decals and creates the developer products. The game is fully
-- playable with the fallback blob rendering while ids are 0.

local Config = {}

Config.GameName = "Slime.io"
Config.PlaceName = "slime_io_main"

-- Arena (forest clearing)
Config.ArenaRadius = 260
Config.GroundY = 0

-- Player / mass
Config.StartMass = 24
Config.MinSplitMass = 42
Config.MaxCells = 8
Config.MergeDelaySeconds = 12
Config.SplitBoostSpeed = 46
Config.EjectMinMass = 34
Config.EjectMass = 13
Config.EjectValue = 10
Config.EatRatio = 1.15 -- attacker mass must be >= victim mass * this
Config.EatGainFactor = 0.82 -- fraction of victim mass gained
Config.BaseSpeed = 30 -- studs/s at start mass
Config.MinSpeed = 9
Config.SpeedMassExponent = 0.22

-- Fruits (the food). weight = spawn chance weight, value = mass gained.
Config.Fruits = {
	{ id = "morango", name = "Morango", emoji = "🍓", value = 3, weight = 34, color = Color3.fromRGB(232, 72, 96), radius = 0.85 },
	{ id = "laranja", name = "Laranja", emoji = "🍊", value = 4, weight = 26, color = Color3.fromRGB(245, 145, 45), radius = 0.95 },
	{ id = "uva", name = "Uva", emoji = "🍇", value = 6, weight = 18, color = Color3.fromRGB(140, 82, 200), radius = 1.05 },
	{ id = "maca", name = "Maçã", emoji = "🍎", value = 8, weight = 12, color = Color3.fromRGB(205, 45, 55), radius = 1.15 },
	{ id = "melancia", name = "Melancia", emoji = "🍉", value = 14, weight = 7, color = Color3.fromRGB(70, 175, 95), radius = 1.4 },
	{ id = "abacaxi", name = "Abacaxi", emoji = "🍍", value = 22, weight = 3, color = Color3.fromRGB(240, 200, 60), radius = 1.55 },
}
Config.GoldenFruit = {
	id = "dourada",
	name = "Fruta Dourada",
	emoji = "⭐",
	value = 250,
	color = Color3.fromRGB(255, 205, 55),
	radius = 1.9,
}
Config.FruitTargetCount = 110

-- Safe grove (newbie protection, server-authoritative)
Config.SafeZoneRadius = 70
Config.SafeMassThreshold = 120 -- protection ends above this total mass
Config.SafeMaxSeconds = 45 -- max continuous protected time in the grove

-- Random events
Config.EventMinInterval = 70
Config.EventMaxInterval = 115
Config.SpeedEventMultiplier = 1.35
Config.SpeedEventDuration = 20
Config.FruitRainCount = 36

-- Persistent titles by best mass ever reached.
Config.Titles = {
	{ mass = 0, name = "Broto" },
	{ mass = 80, name = "Guloso" },
	{ mass = 200, name = "Bolota" },
	{ mass = 400, name = "Tanque" },
	{ mass = 700, name = "Colosso" },
	{ mass = 1000, name = "Gigante" },
	{ mass = 2000, name = "Titã" },
	{ mass = 4000, name = "Rei Slime" },
	{ mass = 8000, name = "Lenda da Clareira" },
}

-- Skins / cosmetics. productId 0 = not for sale yet (placeholder).
Config.Skins = {
	{ id = "azul", name = "Azul Clássico", color = Color3.fromRGB(35, 140, 245), priceRobux = 0, productId = 0 },
	{ id = "rosa", name = "Rosa Chiclete", color = Color3.fromRGB(245, 120, 180), priceRobux = 49, productId = 0 },
	{ id = "verde", name = "Verde Menta", color = Color3.fromRGB(70, 205, 140), priceRobux = 49, productId = 0 },
	{ id = "roxo", name = "Roxo Violeta", color = Color3.fromRGB(150, 90, 230), priceRobux = 79, productId = 0 },
	{ id = "laranja", name = "Laranja Pôr-do-Sol", color = Color3.fromRGB(250, 150, 55), priceRobux = 79, productId = 0 },
	{ id = "dourado", name = "Dourado Real", color = Color3.fromRGB(250, 200, 60), priceRobux = 199, productId = 0 },
	{ id = "galaxia", name = "Galáxia", color = Color3.fromRGB(60, 50, 140), priceRobux = 299, productId = 0 },
}

-- Monetization placeholders. Set real developer product ids here.
-- Paid revive restores the full death mass, limited to
-- PaidReviveMaxPerMatch times per player per match session
-- (server-tracked, resets when they leave and rejoin).
Config.PaidRespawnProductId = 0
Config.PaidReviveMaxPerMatch = 3

-- Sprite sheets (upload as decals, paste ids here).
-- Files to upload live in games/maps/slime-io/game/assets/slime/ :
--   slime-walk-8direcoes-sheet.png  (16 cols x 8 rows, cell 384x384)
--   slime-idle-8direcoes-sheet.png  (6 cols x 8 rows, cell 512x512)
--   slime-jump-8direcoes-sheet.png  (16 cols x 8 rows, cell 384x480)
-- Row order in every sheet: N, NE, E, SE, S, SW, W, NW.
-- Fruit sprites live in game/assets/fruits/ (morango, laranja, uva,
-- melancia, fruta-dourada PNGs); upload each and paste its id below.
-- Scenery sprites live in game/assets/cenario/ (arvore, pinheiro,
-- arbusto, flores, pedra PNGs, transparent); upload each and paste its
-- id in ScenerySpriteIds below. While a scenery id is 0, ArenaBuilder
-- keeps the Part-built version of that prop as fallback, per type.
-- While any other id is 0 the client falls back to emoji/blob rendering.
-- IMPORTANT: these are DECAL ids. Never draw them directly in an
-- ImageLabel (blank image = invisible character); AssetResolver turns
-- each decal into its underlying texture and proves it loads before
-- any fallback is hidden.
Config.Assets = {
	WalkSheetId = 89503692221412,
	WalkCell = Vector2.new(384, 384),
	WalkFrames = 16,
	IdleSheetId = 133934080245479,
	IdleCell = Vector2.new(512, 512),
	IdleFrames = 6,
	JumpSheetId = 117363308788933,
	JumpCell = Vector2.new(384, 480),
	JumpFrames = 16,
	FruitSpriteIds = {
		morango = 82914535403203,
		laranja = 81772216386240,
		uva = 118310106134678,
		maca = 0, -- no sprite yet, emoji fallback
		melancia = 139810623363079,
		abacaxi = 0, -- no sprite yet, emoji fallback
		dourada = 85517820948594,
		blob = 0,
	},
	-- 2.5D scenery sprites (game/assets/cenario/*.png). Non-zero id =
	-- billboard sprite prop; 0 = Part-built fallback for that type.
	ScenerySpriteIds = {
		arvore = 75866180268050, -- round tree (ring + inner trees)
		pinheiro = 111230035864938, -- pine (alternates with arvore in the ring)
		arbusto = 110048462929684, -- bush (hedge ring + scattered bushes)
		flores = 112597190627572, -- flower bed patch
		pedra = 117071543089894, -- rock (scattered + pond shore)
	},
}

function Config.radiusForMass(mass: number): number
	return 2.4 + math.sqrt(math.max(mass, 1)) * 0.68
end

function Config.speedForMass(mass: number): number
	local speed = Config.BaseSpeed * (Config.StartMass / math.max(mass, Config.StartMass)) ^ Config.SpeedMassExponent
	return math.max(Config.MinSpeed, speed)
end

function Config.titleForMass(mass: number): string
	local title = Config.Titles[1].name
	for _, entry in Config.Titles do
		if mass >= entry.mass then
			title = entry.name
		end
	end
	return title
end

function Config.skinById(id: string)
	for _, skin in Config.Skins do
		if skin.id == id then
			return skin
		end
	end
	return Config.Skins[1]
end

return Config
