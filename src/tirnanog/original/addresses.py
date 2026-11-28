"""The original game's memory map: where it keeps what.

Addresses of the 48K release, as loaded from the TAP. The record layouts
are described with their readers in :mod:`.records` and in
docs/reverse-engineering.md. Names follow the community SkoolKit
disassembly (mrcook/zx-spectrum-games, luny.co.uk "tirdis") where it has
one.
"""

CODE_START = 0x5E24         # start of the game code; zero here means a wrong TAP

# ------------------------------------------------------------ areas
AREA_TABLE = 0xE010         # 23 area records, area n at AREA_TABLE + AREA_SIZE * (n - 1)
AREA_SIZE = 26
AREA_COUNT = 23

# Fields of an area record (offsets).
AREA_SCENERY_ITEMS = 0      # word: single scenery bitmaps
AREA_SCENERY_STRINGS = 2    # word: scenery rows, with the exits (doors) in them
AREA_EW_ROADS = 4           # word: east-west road table (axis = v)
AREA_NS_ROADS = 6           # word: north-south road table (axis = u)
AREA_OBJECTS = 8            # word: object-list head slot
AREA_ROTATION = 10          # byte: compass offset, local + rotation = true direction
AREA_SIDHE = 11             # word: the area's Sidhe record, 0 if none
AREA_BACKGROUND = 13        # byte: 0 open land, 1 interior, 2 cave
AREA_SKY = 14               # byte: sky attribute (interiors)
AREA_GROUND = 15            # byte: ground attribute (interiors)
AREA_NEIGHBOURS = 16        # 4 bytes: the area beyond each local side, 0 if none
AREA_NAME = 20              # word: the area's name

START_AREA = 5              # HeroInit (0x60AC): the Altar of the Seal ...
START_V, START_U = 50, 70   # ... at ($DFC3, $DFC5) = (100, 140), as half values

# ------------------------------------------------------------ objects
OBJECT_HEADS = 0xEF0D       # 66 list-head words, one per object list
OBJECT_HEAD_COUNT = 66
OBJECT_RECORDS = (0xEF91, 0xF400)   # where object records may lie
CAVE_LISTS = 0xEF55         # ($DFFF): list base for caves limited to one area
TREASURES = 0xF34B          # 4 objects handed over by actions (0xF395)

# ------------------------------------------------------------ graphics
BITMAP_TABLE = 0x9034       # 256 entries of 4 bytes: offset word, height, width
BITMAP_DATA = 0x9436        # pixel data, at BITMAP_DATA + offset
BITMAP_COUNT = 256
HERO_MASKS = 0x7F87         # mask bitmap number per hero frame
SKY_COLOURS = 0x6352        # 4 compass points x 8 attribute rows
CHARSET = 0xFD00            # 96 glyphs of 8 bytes, characters 0x20..0x7F

# ------------------------------------------------------------ older view
# The location table seen from 8 bytes into the area records (see
# :mod:`.catalogue`); kept for the raw dump.
LOCATION_TABLE = 0xE018
LOCATION_COUNT = 22
