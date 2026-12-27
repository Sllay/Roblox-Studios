local ArenaBuilder = require(script.Parent:WaitForChild("ArenaBuilder"))
local GameServer = require(script.Parent:WaitForChild("GameServer"))

ArenaBuilder.build()
GameServer.start()
print("slime_io_main started")
