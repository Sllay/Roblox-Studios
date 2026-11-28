-- Generated from character-profile.json by tools/character_rig.py; do not edit.
local HttpService = game:GetService("HttpService")
return HttpService:JSONDecode([==[
{
  "schemaVersion": 1,
  "id": "abyss-blocky-v1",
  "rigType": "R15",
  "hipHeight": 2,
  "parts": [
    {
      "name": "HumanoidRootPart",
      "size": [
        2,
        2,
        1
      ],
      "center": [
        0,
        3,
        0
      ],
      "palette": "hidden"
    },
    {
      "name": "LowerTorso",
      "size": [
        1.8,
        0.7,
        1
      ],
      "center": [
        0,
        2.85,
        0
      ],
      "palette": "cloth"
    },
    {
      "name": "UpperTorso",
      "size": [
        2,
        1.1,
        1
      ],
      "center": [
        0,
        3.75,
        0
      ],
      "palette": "cloth"
    },
    {
      "name": "Head",
      "size": [
        1.25,
        1.2,
        1.2
      ],
      "center": [
        0,
        4.9,
        0
      ],
      "palette": "skin"
    },
    {
      "name": "LeftUpperArm",
      "size": [
        0.68,
        1,
        0.76
      ],
      "center": [
        -1.36,
        3.75,
        0
      ],
      "palette": "cloth"
    },
    {
      "name": "LeftLowerArm",
      "size": [
        0.64,
        0.9,
        0.72
      ],
      "center": [
        -1.36,
        2.8,
        0
      ],
      "palette": "skin"
    },
    {
      "name": "LeftHand",
      "size": [
        0.64,
        0.5,
        0.72
      ],
      "center": [
        -1.36,
        2.1,
        0
      ],
      "palette": "skin"
    },
    {
      "name": "LeftUpperLeg",
      "size": [
        0.92,
        1,
        0.86
      ],
      "center": [
        -0.5,
        2,
        0
      ],
      "palette": "cloth"
    },
    {
      "name": "LeftLowerLeg",
      "size": [
        0.86,
        1.1,
        0.82
      ],
      "center": [
        -0.5,
        0.95,
        0
      ],
      "palette": "cloth"
    },
    {
      "name": "LeftFoot",
      "size": [
        0.86,
        0.4,
        1.05
      ],
      "center": [
        -0.5,
        0.2,
        -0.115
      ],
      "palette": "boot"
    },
    {
      "name": "RightUpperArm",
      "size": [
        0.68,
        1,
        0.76
      ],
      "center": [
        1.36,
        3.75,
        0
      ],
      "palette": "cloth"
    },
    {
      "name": "RightLowerArm",
      "size": [
        0.64,
        0.9,
        0.72
      ],
      "center": [
        1.36,
        2.8,
        0
      ],
      "palette": "skin"
    },
    {
      "name": "RightHand",
      "size": [
        0.64,
        0.5,
        0.72
      ],
      "center": [
        1.36,
        2.1,
        0
      ],
      "palette": "skin"
    },
    {
      "name": "RightUpperLeg",
      "size": [
        0.92,
        1,
        0.86
      ],
      "center": [
        0.5,
        2,
        0
      ],
      "palette": "cloth"
    },
    {
      "name": "RightLowerLeg",
      "size": [
        0.86,
        1.1,
        0.82
      ],
      "center": [
        0.5,
        0.95,
        0
      ],
      "palette": "cloth"
    },
    {
      "name": "RightFoot",
      "size": [
        0.86,
        0.4,
        1.05
      ],
      "center": [
        0.5,
        0.2,
        -0.115
      ],
      "palette": "boot"
    }
  ],
  "joints": [
    {
      "name": "Root",
      "parent": "HumanoidRootPart",
      "child": "LowerTorso",
      "pivot": [
        0,
        2.85,
        0
      ]
    },
    {
      "name": "Waist",
      "parent": "LowerTorso",
      "child": "UpperTorso",
      "pivot": [
        0,
        3.2,
        0
      ]
    },
    {
      "name": "Neck",
      "parent": "UpperTorso",
      "child": "Head",
      "pivot": [
        0,
        4.3,
        0
      ]
    },
    {
      "name": "LeftShoulder",
      "parent": "UpperTorso",
      "child": "LeftUpperArm",
      "pivot": [
        -1.02,
        4.1,
        0
      ]
    },
    {
      "name": "LeftElbow",
      "parent": "LeftUpperArm",
      "child": "LeftLowerArm",
      "pivot": [
        -1.36,
        3.25,
        0
      ]
    },
    {
      "name": "LeftWrist",
      "parent": "LeftLowerArm",
      "child": "LeftHand",
      "pivot": [
        -1.36,
        2.35,
        0
      ]
    },
    {
      "name": "LeftHip",
      "parent": "LowerTorso",
      "child": "LeftUpperLeg",
      "pivot": [
        -0.5,
        2.5,
        0
      ]
    },
    {
      "name": "LeftKnee",
      "parent": "LeftUpperLeg",
      "child": "LeftLowerLeg",
      "pivot": [
        -0.5,
        1.5,
        0
      ]
    },
    {
      "name": "LeftAnkle",
      "parent": "LeftLowerLeg",
      "child": "LeftFoot",
      "pivot": [
        -0.5,
        0.4,
        0
      ]
    },
    {
      "name": "RightShoulder",
      "parent": "UpperTorso",
      "child": "RightUpperArm",
      "pivot": [
        1.02,
        4.1,
        0
      ]
    },
    {
      "name": "RightElbow",
      "parent": "RightUpperArm",
      "child": "RightLowerArm",
      "pivot": [
        1.36,
        3.25,
        0
      ]
    },
    {
      "name": "RightWrist",
      "parent": "RightLowerArm",
      "child": "RightHand",
      "pivot": [
        1.36,
        2.35,
        0
      ]
    },
    {
      "name": "RightHip",
      "parent": "LowerTorso",
      "child": "RightUpperLeg",
      "pivot": [
        0.5,
        2.5,
        0
      ]
    },
    {
      "name": "RightKnee",
      "parent": "RightUpperLeg",
      "child": "RightLowerLeg",
      "pivot": [
        0.5,
        1.5,
        0
      ]
    },
    {
      "name": "RightAnkle",
      "parent": "RightLowerLeg",
      "child": "RightFoot",
      "pivot": [
        0.5,
        0.4,
        0
      ]
    }
  ],
  "sockets": [
    {
      "id": "head",
      "part": "Head",
      "offset": [
        0,
        0.6,
        0
      ]
    },
    {
      "id": "face",
      "part": "Head",
      "offset": [
        0,
        0,
        -0.6
      ]
    },
    {
      "id": "chest",
      "part": "UpperTorso",
      "offset": [
        0,
        0,
        -0.5
      ]
    },
    {
      "id": "back",
      "part": "UpperTorso",
      "offset": [
        0,
        0,
        0.5
      ]
    },
    {
      "id": "waist",
      "part": "LowerTorso",
      "offset": [
        0,
        0,
        0.5
      ]
    },
    {
      "id": "left-hand",
      "part": "LeftHand",
      "offset": [
        0,
        -0.15,
        -0.36
      ]
    },
    {
      "id": "left-shoulder",
      "part": "LeftUpperArm",
      "offset": [
        0,
        0.5,
        0
      ]
    },
    {
      "id": "left-forearm",
      "part": "LeftLowerArm",
      "offset": [
        0,
        0,
        -0.36
      ]
    },
    {
      "id": "left-thigh",
      "part": "LeftUpperLeg",
      "offset": [
        0,
        0,
        -0.43
      ]
    },
    {
      "id": "left-foot",
      "part": "LeftFoot",
      "offset": [
        0,
        0.2,
        0
      ]
    },
    {
      "id": "right-hand",
      "part": "RightHand",
      "offset": [
        0,
        -0.15,
        -0.36
      ]
    },
    {
      "id": "right-shoulder",
      "part": "RightUpperArm",
      "offset": [
        0,
        0.5,
        0
      ]
    },
    {
      "id": "right-forearm",
      "part": "RightLowerArm",
      "offset": [
        0,
        0,
        -0.36
      ]
    },
    {
      "id": "right-thigh",
      "part": "RightUpperLeg",
      "offset": [
        0,
        0,
        -0.43
      ]
    },
    {
      "id": "right-foot",
      "part": "RightFoot",
      "offset": [
        0,
        0.2,
        0
      ]
    }
  ],
  "palettes": {
    "default": {
      "skin": [
        208,
        165,
        124
      ],
      "cloth": [
        78,
        105,
        118
      ],
      "boot": [
        68,
        58,
        49
      ]
    },
    "slate": {
      "skin": [
        170,
        126,
        96
      ],
      "cloth": [
        75,
        75,
        95
      ],
      "boot": [
        48,
        48,
        58
      ]
    }
  },
  "defaultPalette": "default"
}
]==])
