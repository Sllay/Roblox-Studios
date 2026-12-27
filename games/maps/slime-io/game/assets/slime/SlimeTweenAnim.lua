-- SlimeTweenAnim.lua
-- Animacao do slime 2.5D so com tween de Scale (Size), margem (Position)
-- e Rotation. Nao troca imagem e nao usa pulo: a base fica presa no chao.
--
-- Uso:
--   local SlimeAnim = require(path.to.SlimeTweenAnim)
--   local anim = SlimeAnim.new(imageLabel) -- ImageLabel dentro do BillboardGui
--   anim:Idle()  -- parado, respirando
--   anim:Walk()  -- andando, arrastando a parte de baixo (sem pular)
--   anim:Jump()  -- pulo de gelatina (agacha, estica, pousa achatado)
--   anim:Stop()  -- para e volta pro tamanho/posicao original
--
-- Importante: o AnchorPoint fica (0.5, 1), ou seja, o sprite escala
-- a partir da base. E isso que mantem o slime colado no chao enquanto
-- ele achata e estica.

local TweenService = game:GetService("TweenService")

local SlimeAnim = {}
SlimeAnim.__index = SlimeAnim

function SlimeAnim.new(label: ImageLabel)
	local self = setmetatable({}, SlimeAnim)
	self.Label = label
	self.BaseSize = label.Size
	self.BasePosition = label.Position
	self.Tweens = {}
	label.AnchorPoint = Vector2.new(0.5, 1)
	return self
end

function SlimeAnim:_size(sx: number, sy: number): UDim2
	local b = self.BaseSize
	return UDim2.new(b.X.Scale * sx, b.X.Offset * sx, b.Y.Scale * sy, b.Y.Offset * sy)
end

function SlimeAnim:_pos(marginX: number): UDim2
	local b = self.BasePosition
	return UDim2.new(b.X.Scale, b.X.Offset + marginX, b.Y.Scale, b.Y.Offset)
end

function SlimeAnim:_clear()
	self._walkGeneration = (self._walkGeneration or 0) + 1
	for _, tween in self.Tweens do
		tween:Cancel()
	end
	table.clear(self.Tweens)
end

function SlimeAnim:Stop()
	self:_clear()
	self.Label.Size = self.BaseSize
	self.Label.Position = self.BasePosition
	self.Label.Rotation = 0
end

-- Idle: respiracao lenta. Estica pra cima afinando, depois achata
-- alargando, com um balancinho minimo. Loop de 2.4s (1.2s vai, 1.2s volta).
function SlimeAnim:Idle()
	self:_clear()
	local info = TweenInfo.new(1.2, Enum.EasingStyle.Sine, Enum.EasingDirection.InOut, -1, true)
	local tween = TweenService:Create(self.Label, info, {
		Size = self:_size(0.974, 1.035),
		Rotation = 0.7,
	})
	table.insert(self.Tweens, tween)
	tween:Play()
end

-- Jump: pulo de gelatina so com tween de scale + margem vertical.
-- Agacha (squash), estica subindo, flutua no topo, estica caindo,
-- achata no pouso e rebate ate assentar. rise = altura em pixels
-- da margem (Position Y); ajusta pro tamanho do teu BillboardGui.
function SlimeAnim:Jump(rise: number?)
	self:_clear()
	local label = self.Label
	local height = rise or 120
	local function posY(up: number): UDim2
		local b = self.BasePosition
		return UDim2.new(b.X.Scale, b.X.Offset, b.Y.Scale, b.Y.Offset - up)
	end

	-- { duracao, easing, Size, Position }
	local steps = {
		{ 0.16, Enum.EasingStyle.Sine, self:_size(1.10, 0.82), posY(0) },              -- agacha
		{ 0.14, Enum.EasingStyle.Quad, self:_size(0.92, 1.14), posY(height * 0.3) },   -- estica e sai do chao
		{ 0.18, Enum.EasingStyle.Quad, self:_size(0.98, 1.03), posY(height) },         -- topo
		{ 0.08, Enum.EasingStyle.Sine, self:_size(1.00, 1.00), posY(height * 1.05) },  -- flutua
		{ 0.16, Enum.EasingStyle.Quad, self:_size(0.94, 1.11), posY(height * 0.35) },  -- cai esticado
		{ 0.07, Enum.EasingStyle.Quad, self:_size(1.11, 0.80), posY(0) },              -- pouso achatado
		{ 0.10, Enum.EasingStyle.Sine, self:_size(0.97, 1.05), posY(0) },              -- rebate
		{ 0.08, Enum.EasingStyle.Sine, self:_size(1.00, 1.00), posY(0) },              -- assenta
	}

	local index = 0
	local function nextStep()
		index += 1
		local step = steps[index]
		if not step then
			return
		end
		local info = TweenInfo.new(step[1], step[2], Enum.EasingDirection.Out)
		local tween = TweenService:Create(label, info, { Size = step[3], Position = step[4] })
		table.insert(self.Tweens, tween)
		tween.Completed:Once(nextStep)
		tween:Play()
	end
	nextStep()
end

-- WalkTween: versao antiga do walk, so com tween (rotacao + squash).
-- Fica como reserva; o Walk() abaixo e o de arrasto.
function SlimeAnim:WalkTween()
	self:_clear()
	local label = self.Label
	local playing = true
	local stepInfo = TweenInfo.new(0.18, Enum.EasingStyle.Sine, Enum.EasingDirection.InOut)

	local poses = {
		{ Size = self:_size(1.066, 0.88), Rotation = 8, Position = self:_pos(30) },
		{ Size = self:_size(0.972, 1.05), Rotation = 0, Position = self:_pos(0) },
		{ Size = self:_size(1.066, 0.88), Rotation = -8, Position = self:_pos(-30) },
		{ Size = self:_size(0.972, 1.05), Rotation = 0, Position = self:_pos(0) },
	}

	local index = 0
	local function nextPose()
		if not playing then
			return
		end
		index = index % #poses + 1
		local tween = TweenService:Create(label, stepInfo, poses[index])
		table.insert(self.Tweens, tween)
		tween.Completed:Once(nextPose)
		tween:Play()
	end

	-- Cancela o ciclo quando outra animacao (ou Stop) limpar os tweens.
	local originalClear = self._clear
	self._clear = function(s)
		playing = false
		originalClear(s)
		s._clear = originalClear
	end

	nextPose()
end

-- Walk: arrasto de gelatina. A parte de cima vai pra frente e depois
-- pra tras (shear), e a parte de baixo vem arrastando atras, sem rotacao
-- e sem pulo. ImageLabel nao tem tween de shear no Roblox, entao esse
-- movimento vai pelos frames da spritesheet (16 colunas x 8 direcoes,
-- celula 384x384), ja gerados com o arrasto aplicado.
--
-- Antes de usar: sobe a slime-walk-8direcoes-sheet.png como decal e
-- coloca o id dela aqui embaixo. Direcoes (linha da sheet):
--   0=N  1=NE  2=E  3=SE  4=S  5=SW  6=W  7=NW
local WALK_SHEET_ID = "rbxassetid://0" -- <-- troca pelo id da sheet
local WALK_CELL = 384
local WALK_FRAMES = 16
local WALK_FRAME_TIME = 0.08 -- ciclo completo de 1.28s, arrasto lento e suave

function SlimeAnim:Walk(directionRow: number?)
	self:_clear()
	local label = self.Label
	local row = directionRow or 4
	label.Image = WALK_SHEET_ID
	label.ImageRectSize = Vector2.new(WALK_CELL, WALK_CELL)
	label.Size = self.BaseSize
	label.Position = self.BasePosition
	label.Rotation = 0

	local generation = (self._walkGeneration or 0) + 1
	self._walkGeneration = generation
	task.spawn(function()
		local col = 0
		while self._walkGeneration == generation do
			label.ImageRectOffset = Vector2.new(col * WALK_CELL, row * WALK_CELL)
			col = (col + 1) % WALK_FRAMES
			task.wait(WALK_FRAME_TIME)
		end
	end)
end

return SlimeAnim
