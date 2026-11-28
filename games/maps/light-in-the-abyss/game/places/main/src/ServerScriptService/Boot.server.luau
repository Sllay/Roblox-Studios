--!strict
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local version = require(ReplicatedStorage:WaitForChild("PlatformShared"):WaitForChild("Version"))
print("light_in_the_abyss_main started. Shared version:", version.major, version.minor, version.patch)

local characterController = require(script.Parent:WaitForChild("CharacterController"))
local motion = require(script.Parent:WaitForChild("MotionServer"))
motion.start()
characterController.start()
