--!strict
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local version = require(ReplicatedStorage:WaitForChild("PlatformShared"):WaitForChild("Version"))
print("light_in_the_abyss_main started. Shared version:", version.major, version.minor, version.patch)

local characterController = require(script.Parent:WaitForChild("CharacterController"))
local motion = require(script.Parent:WaitForChild("MotionServer"))
local Runtime = require(script.Parent:WaitForChild("RuntimeService"))
local Region = require(script.Parent:WaitForChild("RegionRuntime"))
require(script.Parent:WaitForChild("ExplorationLab")).start()
Runtime.start()
Region.start()
motion.start()
characterController.start()
