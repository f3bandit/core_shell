# Core patches: Super MemCard and fast file loading

A core patch changes a **stock** core's bitstream on the MiSTer, as the core loads, without its source and without
Quartus. Coreshell applies two kinds, and nothing else (`coreshell/corepatches.py`):

- **Super MemCard** (`patches/<core>.memcard.cspatch`): only when a launch needs one, or with `"memcard_patch": true`
  in `coreshell/settings/coreshell.json` for every launch (off by default). Today that's one: the PSX core with the
  real memory cards in the front ports under any controller type (the stock core only lets a card in when that Pad is
  the front port's controller, SNAC-portN).
- **Fast file loading** (`patches/<core>.fastload.cspatch`, Dec 2026): every launch of that exact stock core under a
  Main with the fast path (Phosphor's, corehost); `"fast_load": false` turns it off. Today: SNES 20260823,
  MegaDrive 20260603, S32X 20260603, Gameboy 20260603, and the arcade core jtrungun. Below. A test: the release
  leaves these patches and `corepatch/fastload/` out (release.yml), so on a console nothing is patched for it.

`PSX_20260807.memcard.cspatch` (Nov 27 2026) makes the core's own options mean what they say: **SNAC MemCard =
Real** is the memory cards in the front ports with any Pad type from USB (NeGcon, DualShock, GunCon...: a pad command
goes to the core's own pad of that type, a card command to the card in that front port; only the first byte a game
sends after selecting the port counts). A Pad set to Off keeps its virtual card; Pad = SNAC-portN, SNAC MemCard =
Virtual and multitap are stock. Coreshell uses the patched core when the core will run with SNAC MemCard = Real and
a Pad that is neither SNAC-portN nor Off (its .CFG with what Coreshell sets over it); nothing else is set, with any
Main. (It replaces the first patch, Nov 22, digital pads only, picked as a Pad choice "USB pad + front-port card":
old picks become SNAC MemCard = Real with the Pad they had.) Built by `psx_anypad/build.sh`, checked by
`psx_anypad/check.py` (every input of the changed logic, and the stock core's behaviour from the same checker).

No core is patched for the front port's controller. Controllers are USB (or Bluetooth) in Main, the frontend and
every core, as on a stock MiSTer. (A front-port pad patch, `frontpad.v`, was built and tested on NES and SNES on
Nov 14 2026 and dropped: it's in the git history only.)

No modified core is ever distributed: a patch holds only the change and is refused for any file but the exact
stock core it was made for.

## How a patch is made (on a PC)

A change to logic the core already has (the PSX card's): `tools/lutpatch` (libmistral) changes one ALM's LUT mask
(and input mode) and refuses unless the ALM is what it was worked out on; then `mkpatch.py` makes the difference.

A few LUTs with no flip-flops (the PSX patch): nextpnr places them into ALMs the stock core leaves unused inside its
own logic blocks (`NPNR_FREE_ALMS`; the block's clock and clear lines stay the stock core's), reads stock nodes
(`NPNR_TAPS` NAME=RNODE) and takes over the stock LAB inputs it drives (`NPNR_SINKS`); `lutpatch` then makes the
stock LUTs behind those inputs pass them through. A free ALM ahead of a stock adder chain has to be checked by hand: the
chain must not take its carry from it (the PSX patch: LAB 030.046's chain makes its own carry at ALM 2, so it reads
none from the new ALM 0; the other new ALMs have no stock chain after them).

New logic in free space: `build_patch.py STOCK.rbf --design DESIGN.v --name memcard.vN` (it refuses any other name):

1. `tools/coremap` (libmistral): the nodes the design connects to, a global clock fed straight from a board clock
   pin, and the free logic blocks that clock reaches.
2. `tools/baselinks`: the stock core's routing as the current Mistral decodes it; the clock-mux leaves the pinned
   Mistral can't see are blocked too.
3. yosys: the design.
4. nextpnr-mistral with `nextpnr-base.patch` (`NPNR_BASE_RBF`): placed into the densest group of free blocks,
   routed only through routing the stock core doesn't use (a shared node keeps its stock source), retried without
   any block the stock core's routing boxes in. It must reach 60 MHz or no patch is made.
5. `tools/coreverify`: every stock link kept but the ones into nodes taken over on purpose, every stock block
   setting unchanged, and nothing added touches a stock clock mux.
6. `mkpatch.py`: the difference as `<core>.memcard.vN.cspatch`.

## Fast file loading (`fastload/`)

Main sends a core its files over the HPS GPIO bus: hps_io's FIO protocol, a GPO write and a wait for hps_io's
acknowledge per 16-bit word (about 1.5 MB/s). `fastload/fastload.v` adds a small block (an AXI write slave, one
32-bit holding register, a player) that takes those words from the HPS **lightweight bridge** instead (an AXI3 write
anywhere in 0xFF200000..0xFF3FFFFF, 32 bits = two words, low half first). The bridge is unused by stock cores (its
clock is routed in the same way Quartus routes the f2sdram ports'); the free f2sdram ports aren't reachable (u-boot
configures them).

The block plays each word into the core exactly the way Main does: it takes over the inputs of the core's second GPIO
synchroniser (`gp_outr`) for data (GPO 15:0) and strobe (GPO 17), reads the first synchroniser's outputs (`gp_outd`)
so everything else passes through unchanged, and waits on hps_io's acknowledge (GPI 17) for every word. The core,
its hps_io and its loader are untouched; the FIO commands, the start and end of a file still come from Main.

- GPO 21 (unused by stock cores): fast mode. While it's 1 the block drives data and strobe; Main keeps GPO 17 low.
- GPI 25 (0 in stock cores, through a GOUT inverter the stock core sets: the block drives its inverse): 1 = fast mode
  on and everything sent played. Main toggles GPO 21 on, off, on and needs GPI 25 to follow each time before it
  touches the bridge; a core that doesn't follow loads the usual way.
- Main (phosphor-main / corehost `fpga_fastload_write`): only for the core file named in `/tmp/fastload.ok`
  (Coreshell writes it at launch), writes the data with `writel` to the bridge, `dsb`, waits for GPI 25, clears GPO 21.

Which cores it's for: only cores that load big files over the GPIO bus. A core whose Load entry carries a DDR
address in its CONF_STR (`F...,Load,300C0000`: GBA, N64) has Main copy the file straight into DDR already, NeoGeo's
loader does the same for its big ROMs (Metal Slug 3, 90 MB: about 8 s stock), and PSX reads its disc a sector at a
time at CD speed. Those gain nothing (and GBA, N64 and PSX use 94-99% of the chip). Checked Dec 5 2026.

Measured on a SuperStation One (Dec 5-6 2026, Phosphor's Main), games running after: SNES Bahamut Lagoon (8 MB) 6210
ms → 1882 / 1907 ms, Super Metroid (3 MB) 986 ms, and the stock core with fast mode asked loads the usual way (6338
ms); MegaDrive Cave Story (4 MB) 3.08 → 0.89 s; S32X Doom (3 MB) 2.03 → 0.59 s; Gameboy Star Ocean – Blue Sphere
(GBC, 4 MB) 3.09 → 1.76 s (the core holds Main's acknowledge on every word). Each patch: coreverify 0 lost, 0
changed, and fastcheck PASS (MegaDrive with ACK_MODEL: its acknowledge waits on its memory controller, outside the
simulated part, the stock core's the same).

Arcade (Dec 6 2026): of 310 arcade cores that load over the GPIO bus, the ones with the biggest ROM sets (CPS2, CPS3,
PGM, Cave and most CPS1 sets already go to DDR) were tried. jtrungun (Run and Gun, 17 MB) is built;
Raiden 2, Boogie Wings and Night Slashers don't route (router2 and router1; Raiden 2 also at gp_outd: those cores
leave too little room). Main finds an .mra's core in `<arcade root>/cores`, so Coreshell launches an unchanged copy of the
.mra from `/tmp/coreshell/_Arcade` with the patched core in `/tmp/coreshell/_Arcade/cores`, and the real arcade
root's other folders linked there (with no games/mame folder Main reads the ROMs from `<arcade root>/mame`).

jotego's cores (jtframe): their download (jtframe_dwnld.v) writes each byte straight on to SDRAM, keeps one more
while a write is pending, and never asks hps_io to wait, so it relies on Main's pace (about 1 µs a byte). Played as
fast as hps_io acknowledges (about 300 ns), bytes were lost: Street Fighter Zero crashed (ILLEGAL INSTRUCTION) or its
sprites came out damaged at 240 and 320 ns between words; at 400 ns it was right four times out of four, as at 640
and 800 ns (a jtcps15 patch built for the test). `GAP` in the map's `polarity.txt` (clocks of the block's 50 MHz)
holds the words that far apart: jtrungun has 30 (600 ns, half as much again as the least that worked). Measured on a
SuperStation One (Phosphor's Main, "Loading" to the game running): Run and Gun 19.4 → 13.8 s (its attract demo frame
for frame the same as stock). coreverify 0 lost, 0 changed; fastcheck PASS (ACK_MODEL, 16 words in 481 cycles).

No patch where the core has jtframe's DDR load (`JTFRAME_MR_DDRLOAD`): its .mra gives the ROM an address
(`address="0x30000000"`), Main puts the whole ROM in DDR and the core reads it into SDRAM at its own pace. All of
jotego's CPS1 and CPS1.5 .mra files on the SS1 do (39; Street Fighter Zero, CPS Changer: 5.3 s stock from the launch);
only old third-party copies
without the address (the 2 jtcps15 ones in `_Arcade Offset`) load the slow way, 18.7 s. jtrungun isn't built with it.

Building one (`build_fastload.py STOCK.rbf`): the core's map in `fastload/<core>/` (found with core_map:
docs/finding-blocks.md and maps/SNES_20260823.md):

| file | what |
|---|---|
| `taps.txt` | `NAME=NODE` the block reads: CLK50 (the core's 50 MHz global), GO0..15, GO17, GO21 (gp_outd's outputs), ACK, the bridge's write channel |
| `sinks.txt` | `NAME=NODE` it drives: gp_outr's data and strobe inputs (D0..15, D17), GPI 25 (ST), the bridge's clock (LWCLK) and answers |
| `free.txt` | the stock routing into those inputs, freed for the block |
| `free_alms.txt` | ALMs the stock core leaves empty inside its own logic blocks |
| `tiles.txt` | the free logic blocks the block may use |

The map comes from core_map's `tools/bitdecode/fastmap.py` (the synchronisers found by simulating the decoded
core, the rest from the HPS's fixed nodes and coremap; it reproduces the SNES map exactly). `polarity.txt` holds the
block's clock (`FREQ`: 50 for a board clock; a core whose board clocks all go through PLLs gets its own `clk_sys`,
`COREMAP_CLK` for coremap) and where it takes over (`STAGE`: gp_outr's inputs, or gp_outd's when the router can't
reach one), and `GAP`, the least clocks between two words (0: as fast as hps_io acknowledges), for a core whose
loader can't take them that fast. A patch is then checked in core_map's `fastcheck.py`: Main's transfer, slow and fast, into the decoded
patched core, the same words at hps_io's input both times.

nextpnr places and routes it (router2, router1 when router2 doesn't settle; 50 MHz needed; SNES: 119 MHz), `tools/coreverify` (`COREVERIFY_FREE_ALMS`: settings
changes allowed only in those empty ALMs) checks every stock link and setting is kept but the taken-over inputs
(SNES: 0 lost, 18 taken over, 0 changed), `mkpatch.py` makes the patch. The build is reproducible: the same patch,
byte for byte, every time. Checked before the hardware test in a simulation of the decoded patched bitstream
(core_map `tools/bitdecode`): slow loads unchanged, 16 fast words in 202 cycles, every word and address right.

## How it's applied (on the MiSTer)

`corepatch PATCH STOCK.rbf OUT.rbf` (C, static): checks STOCK's MD5, decompresses the logic frames (Cyclone V's
nibble compression), writes the patch's bytes (CRCs included), recompresses, keeps the stock file's own end, and
writes OUT only if its MD5 is the one the patch was checked for. Under a second on the SuperStation.

## Credits

Built on [Mistral](https://github.com/Ravenslofty/mistral) (Olivier Galibert and contributors, BSD 3-Clause), the
open Cyclone V bitstream library, and [nextpnr](https://github.com/YosysHQ/nextpnr) (ISC). `nextpnr-base.patch`
applies to nextpnr at the revision in `nextpnr-base.rev`, built against Mistral `ebfc0dd` (a newer GCC needs
`#include <array>` added to libmistral's headers that use std::array). Mistery
(meathax, BSD 3-Clause) was used to study the stock cores.
