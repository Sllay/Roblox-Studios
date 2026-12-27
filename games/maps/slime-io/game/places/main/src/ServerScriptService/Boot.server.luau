local ArenaBuilder = require(script.Parent:WaitForChild("ArenaBuilder"))
local GameServer = require(script.Parent:WaitForChild("GameServer"))

-- Start the game server FIRST: terrain generation takes a while, and a
-- player who joins during it must already have state, remotes and a
-- parked avatar. Building the arena first left early joiners with dead
-- Play/skin buttons and an avatar death-looping behind the lobby.
GameServer.start()
local ok, err = pcall(ArenaBuilder.build)
if not ok then
	warn("Slime.io arena build failed: " .. tostring(err))
end
print("slime_io_main started")
