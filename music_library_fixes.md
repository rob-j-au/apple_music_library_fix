# Music library fixes (primary list)

Updated 2026-12-26. Every track Music.app reported as "original file could not be found" in the first scan (2026-12-12, 274 tracks) and its current status. Length is h:mm:ss or m:ss.

## Summary

- Originally missing: **274**
- Fixed, re-linked to a local file: **187**
  - Found on disk (relinked in place): 107
  - Found on Pi share (copied to ~/Music/matches): 34
  - Deezer download (FLAC to AIFF, verified): 16
  - iCloud / Apple Music download: 3
  - Internet download (podcast feed): 2
  - Internet download (SoundCloud): 18
  - Internet download (Mixcloud): 1
  - Internet download (YouTube): 4
  - Internet download (hearthis.at): 1
  - Internet Archive (Wayback Machine original mp3): 1
- Fixed, but cloud-only (no local file): **30**. These are now "shared tracks": the exclamation mark is gone and they stream from iCloud Music Library when online, but nothing is stored on this Mac. Download them from Music.app (Song > Download) or `icloud_download.py` to get local files.
- Remaining to fix: **57**. No local file and not in iCloud Music Library; the internet search (podcasts, SoundCloud, Mixcloud, YouTube, Internet Archive) and MixesDB found nothing usable for them. Most are short commercial tracks (under 10 minutes, e.g. AFX Analord) or personal DJ sets.

No file was transcoded unnecessarily. Internet downloads are kept in the format the site served (SoundCloud AAC streams and YouTube AAC are lossy sources copied into an `.m4a` container without re-encoding; podcast, hearthis.at and Internet Archive files are the original mp3s). They are in `~/Music/internet_matches`. Deezer tracks were all served as FLAC and converted to AIFF; each conversion was verified bit-exact (identical decoded audio), see `deezer_fetch_missing.py --verify`. Some internet downloads came from links on MixesDB (see `mixesdb_links.md`) or the Mixcloud search; the two Dommune sets differ from the library length by up to about 2.5 minutes, so they are probably a different cut of the same set. Files that were already on disk under a name ending in " 1" were relinked with `--fuzzy`. Relinking makes Music.app adopt the new file's tags, so some titles and artists changed (e.g. the Chris SSG mix is now titled "Chris SSG").

## Remaining to fix (57)

| # | Artist | Song name | Track | Album | Length | Format | Comments |
|---|---|---|---|---|---|---|---|
| 1 | (none) | Ben Drayton - Deep_Disco - Cosy Nook |  |  | 2:33:45 | AAC (m4a) | iCloud: ineligible; was in ~/Music/iTunes |
| 2 | (none) | Ben Drayton - House Of Mince 5th Birthday 29_5_16 |  |  | 2:36:32 | AAC (m4a) | iCloud: ineligible; was in ~/Music/iTunes |
| 3 | (none) | Ben Drayton - Sextense One 10-12-2023-aiff |  |  | 3:27:27 | AIFF | iCloud: ineligible; no old path |
| 4 | (none) | illumidogg-ish-ben-drayton-at-bad-dog-presents-illumidoggie |  |  | 3:09:15 | AAC (m4a) | iCloud: ineligible; was in ~/Music/iTunes |
| 5 | (none) | RODHAD │ RADIO ONE ESSENTIAL MIX 2016 |  |  | 30:21 | AAC (m4a) | iCloud: not uploaded; was in ~/Music/iTunes; MixesDB and the iTunes folder have the full Rødhåd Essential Mix (about 2 h); this library copy is a 30 min excerpt, so the length check refuses to relink it (--ignore-duration would force it) |
| 6 | AFX | Analord 158b | 7 | Analord 01 | 1:40 | MP3 | iCloud: not uploaded; was on an external drive |
| 7 | AFX | Canticle Drawl | 2 | Analord 01 | 1:45 | MP3 | iCloud: not uploaded; was on an external drive |
| 8 | AFX | Grumpy Acid | 6 | Analord 01 | 3:21 | MP3 | iCloud: not uploaded; was on an external drive |
| 9 | AFX | MC-4 Acid | 3 | Analord 01 | 3:46 | MP3 | iCloud: not uploaded; was on an external drive |
| 10 | AFX | SteppingFilter 101 | 1 | Analord 01 | 4:44 | MP3 | iCloud: not uploaded; was on an external drive |
| 11 | AFX | Untitled | 4 | Analord 01 | 1:31 | MP3 | iCloud: not uploaded; was on an external drive |
| 12 | AFX | Where's Your Girlfriend? | 5 | Analord 01 | 5:05 | MP3 | iCloud: not uploaded; was on an external drive |
| 13 | AFX | Laricheard | 2 | Analord 02 | 2:15 | MP3 | iCloud: not uploaded; was on an external drive |
| 14 | AFX | Phonatacid | 1 | Analord 02 | 9:47 | MP3 | iCloud: not uploaded; was on an external drive |
| 15 | AFX | Pissed Up in SE1 | 3 | Analord 02 | 5:13 | MP3 | iCloud: not uploaded; was on an external drive |
| 16 | AFX | Boxing Day | 1 | Analord 03 | 6:38 | MP3 | iCloud: not uploaded; was on an external drive |
| 17 | AFX | Klop Job | 3 | Analord 03 | 5:23 | MP3 | iCloud: not uploaded; was on an external drive |
| 18 | AFX | Midi Evil Rave 1 | 2 | Analord 03 | 2:43 | MP3 | iCloud: not uploaded; was on an external drive |
| 19 | AFX | Midi Evil Rave 2 | 4 | Analord 03 | 4:04 | MP3 | iCloud: not uploaded; was on an external drive |
| 20 | AFX | Breath March | 4 | Analord 04 | 3:49 | MP3 | iCloud: not uploaded; was on an external drive |
| 21 | AFX | Crying In Your Face | 1 | Analord 04 | 4:25 | MP3 | iCloud: not uploaded; was on an external drive |
| 22 | AFX | Halibut Acid | 3 | Analord 04 | 6:10 | MP3 | iCloud: not uploaded; was on an external drive |
| 23 | AFX | Home Made Polysynth | 2 | Analord 04 | 4:09 | MP3 | iCloud: not uploaded; was on an external drive |
| 24 | AFX | Cilonen | 2 | Analord 05 | 5:35 | MP3 | iCloud: not uploaded; was on an external drive |
| 25 | AFX | Reunion 2 | 1 | Analord 05 | 5:09 | MP3 | iCloud: not uploaded; was on an external drive |
| 26 | AFX | 2 Analogue Talks (Part.1) | 4 | Analord 06 | 1:00 | MP3 | iCloud: not uploaded; was on an external drive |
| 27 | AFX | 2 Analogue Talks (Part.2) | 5 | Analord 06 | 0:52 | MP3 | iCloud: not uploaded; was on an external drive |
| 28 | AFX | Analoggins (Written By Captain | 6 | Analord 06 | 7:21 | MP3 | iCloud: not uploaded; was on an external drive |
| 29 | AFX | Batine Acid | 1 | Analord 06 | 5:29 | MP3 | iCloud: not uploaded; was on an external drive |
| 30 | AFX | I'm Self Employed | 3 | Analord 06 | 4:28 | MP3 | iCloud: not uploaded; was on an external drive |
| 31 | AFX | Snivel Chew | 2 | Analord 06 | 4:05 | MP3 | iCloud: not uploaded; was on an external drive |
| 32 | AFX | AFX Acid 04 | 3 | Analord 07 | 5:40 | MP3 | iCloud: not uploaded; was on an external drive |
| 33 | AFX | Lisbon Acid | 1 | Analord 07 | 8:31 | MP3 | iCloud: not uploaded; was on an external drive |
| 34 | AFX | Pitcard | 2 | Analord 07 | 6:22 | MP3 | iCloud: not uploaded; was on an external drive |
| 35 | AFX | Backdoor.Berbew.Q | 2 | Analord 08 | 4:56 | MP3 | iCloud: not uploaded; was on an external drive |
| 36 | AFX | Backdoor.Spyboter.A | 4 | Analord 08 | 5:05 | MP3 | iCloud: not uploaded; was on an external drive |
| 37 | AFX | PWSteal.Ldpinch.D | 1 | Analord 08 | 3:43 | MP3 | iCloud: not uploaded; was on an external drive |
| 38 | AFX | W32.Deadcode.A | 3 | Analord 08 | 6:16 | MP3 | iCloud: not uploaded; was on an external drive |
| 39 | AFX | Backdoor.Netshadow | 4 | Analord 09 | 4:43 | MP3 | iCloud: not uploaded; was on an external drive |
| 40 | AFX | PWSteal.Bancos.Q | 1 | Analord 09 | 4:45 | MP3 | iCloud: not uploaded; was on an external drive |
| 41 | AFX | Trojan.KILLAV.E | 2 | Analord 09 | 2:59 | MP3 | iCloud: not uploaded; was on an external drive |
| 42 | AFX | W32.Aphex@mm | 3 | Analord 09 | 3:49 | MP3 | iCloud: not uploaded; was on an external drive |
| 43 | AFX | Backdoor.Ranky.S | 3 | Analord 11 | 5:58 | MP3 | iCloud: not uploaded; was on an external drive |
| 44 | AFX | VBS.Redlof.B | 2 | Analord 11 | 4:39 | MP3 | iCloud: not uploaded; was on an external drive |
| 45 | AFX | W32.Mydoom.AU@mm | 1 | Analord 11 | 8:47 | MP3 | iCloud: not uploaded; was on an external drive |
| 46 | AFX | Bwoon Dub | 4 | Analord 2 | 5:55 | MP3 | iCloud: not uploaded; was on an external drive |
| 47 | Alex Roland | Uftrieb | 5 | TBI: the Best in Minimal Techno | 8:03 | MP3 | iCloud: not uploaded; was in ~/Music/iTunes |
| 48 | Ben Drayton | autumn-disorder |  |  | 2:25:35 | AAC (m4a) | iCloud: ineligible; was in ~/Music/iTunes |
| 49 | Ben Drayton | doggin-in-public-ben-drayton-at-bad-dog-25115 |  |  | 2:36:37 | AAC (m4a) | iCloud: ineligible; was in ~/Music/iTunes |
| 50 | Ben Drayton | lovecult-2000-and-fifteen |  |  | 1:08:28 | AAC (m4a) | iCloud: ineligible; was in ~/Music/iTunes |
| 51 | Ben Drayton | pale-blue-microdot-ben-drayton-december-2014 |  |  | 2:32:21 | AAC (m4a) | iCloud: ineligible; was in ~/Music/iTunes |
| 52 | Ben Drayton | Pluto Dreams 16_02_2024 |  |  | 2:55:09 | AIFF | iCloud: ineligible; no old path |
| 53 | Ben Drayton | Springtober 14102022 |  |  | 3:04:44 | MP3 | iCloud: ineligible; no old path |
| 54 | Ben Drayton | unnatural-acts-baddog |  |  | 1:37:54 | AAC (m4a) | iCloud: ineligible; was in ~/Music/iTunes |
| 55 | Fever Ray | When I Grow Up (Scuba's High Up mix) | 8 | When I Grow Up | 6:17 | MP3 | iCloud: not uploaded; was in ~/Music/iTunes; not on Deezer |
| 56 | Superpitcher | say i'm your number one (remix for the congosound) | 3 | total 9 [2008] | 8:10 | MP3 | iCloud: not uploaded; was in ~/Music/iTunes; not on Deezer |
| 57 | Tricky | Hell Is Round The Corner (The Hell and Water Mix) | 1 | Made In Bristol | 4:21 | MP3 | iCloud: not uploaded; was in ~/Music/iTunes; Deezer only has the 3:47 album version (different mix) |

## Fixed, cloud-only (30)

| # | Artist | Song name | Album | Length | iCloud status |
|---|---|---|---|---|---|
| 1 | (none) | A Mix for Thump by Ben Drayton |  | 1:24:28 | uploaded |
| 2 | (none) | ben drayton - christmas 2018 |  | 2:55:49 | uploaded |
| 3 | (none) | ben drayton - saunaday afternoon |  | 2:41:22 | uploaded |
| 4 | (none) | Cabaret x MNML SSGS night Eli Verveine (Tardis Records)-Live @ Dommune 27.02.2013 www.123savemp3.net |  | 57:00 | uploaded |
| 5 | Ben Drayton | Back To Fractality 8-3-2025  | Mixin | 2:33:21 | uploaded |
| 6 | Chris (MNML SSGS) | mnml ssgs - Secret Thirteen presents: exclusive mix 047 - Chris (MNML SSGS) | Secret Thirteen Mix 047 | 1:13:56 | uploaded |
| 7 | Jackmate | mnml ssgs mx07 - Jackmate |  | 1:08:32 | uploaded |
| 8 | mnml ssgs | mnml ssgs - Cio D'Or and Donato Dozzy | http://mnmlssg.blogspot.com | 39:59 | uploaded |
| 9 | mnml ssgs | mnml ssgs mx fnl - donato dozzy |  | 26:16 | uploaded |
| 10 | mnml ssgs | mnml ssgs mx fnl - morphosis (extended version) | http://mnmlssg.blogspot.com | 1:31:21 | uploaded |
| 11 | mnml ssgs | mnml ssgs mx fnl - morphosis (extended version) | http://mnmlssg.blogspot.com | 1:31:22 | uploaded |
| 12 | mnml ssgs | mnml ssgs mx fnl - svreca | http://mnmlssg.blogspot.com | 3:22:21 | uploaded |
| 13 | mnml ssgs | mnml ssgs mx01: bvdub presents waiting for the world to go by | mnml ssgs mix01 | 58:40 | uploaded |
| 14 | mnml ssgs | mnml ssgs mx11: silent servant | http://mnmlssg.blogspot.com/ | 1:11:40 | uploaded |
| 15 | mnml ssgs | mnml ssgs mx12 pt1: donato dozzy @ labyrinth 2008 | http://mnmlssg.blogspot.com/ | 2:01:30 | uploaded |
| 16 | mnml ssgs | mnml ssgs mx12 pt2: donato dozzy @ labyrinth 2008 | http://mnmlssg.blogspot.com/ | 1:46:06 | uploaded |
| 17 | mnml ssgs | mnml ssgs mx21: cio d'or presents planetary nebular 22 | http://mnmlssg.blogspot.com | 1:03:50 | uploaded |
| 18 | mnml ssgs | mnml ssgs mx26: ancient methods - 'fashion is not a part of it' | http://mnmlssg.blogspot.com | 1:17:08 | uploaded |
| 19 | mnml ssgs | mnml ssgs mx29 - delta funktionen | http://mnmlssg.blogspot.com | 1:17:22 | uploaded |
| 20 | mnml ssgs | mnml ssgs mx39 - donato dozzy pt 2 | http://mnmlssg.blogspot.com | 1:35:28 | uploaded |
| 21 | mnml ssgs | mnml ssgs mx47: oni ayhun | http://mnmlssg.blogspot.com | 31:28 | uploaded |
| 22 | mnml ssgs | mnml ssgs mx48: redshape 'twilight zone in rabbit holes' mix | http://mnmlssg.blogspot.com | 52:35 | uploaded |
| 23 | mnml ssgs | mnml ssgs special - john osborn @ panorama bar 9.7.10 | http://mnmlssg.blogspot.com | 2:35:35 | uploaded |
| 24 | mnml ssgs | mnml ssgs special - Rødhåd | http://mnmlssg.blogspot.com | 1:07:40 | uploaded |
| 25 | mnml ssgs | mnml ssgs special - Vril | http://mnmlssg.blogspot.com | 59:22 | uploaded |
| 26 | mnml ssgs | prosumer - ssg special mx | http://mnmlssg.blogspot.com | 1:12:46 | uploaded |
| 27 | natural/electronic.system. | mnml ssgs mx23 natural electronic.system. from napoli to rotterdam mix (part 2) |  | 1:20:41 | uploaded |
| 28 | natural/electronic.system. | mnml ssgs mx23 natural_electronic.system. from napoli to rotterdam mix (part 1) |  | 1:07:24 | uploaded |
| 29 | natural/electronic.system. | mnml ssgs mx23: natural/electronic.system. pt 1  | mnml ssgs mx23: natural/electronic.system. pt 1 | 1:07:24 | uploaded |
| 30 | Norman Nodge | mnml ssgs Mx02 | Mnml Ssgs Mx02 (Mixed) | 1:18:47 | uploaded |

## Fixed, re-linked to a local file (187)

| # | Artist | Song name | Album | Length | Fixed by | Linked file |
|---|---|---|---|---|---|---|
| 1 | (none) | Eric Cloutier Part.01 @ LABYRINTH 2009 |  | 1:09 | Found on disk (relinked in place) | ~/Music/iTunes/Unknown Artist/Unknown Album/Eric Cloutier Part.01 @ LABYRINTH 2009.m4a |
| 2 | (none) | ERIC_CLOUTIER_@_RHYTHM_BURO_BD_8april_2017 |  | 2:33:12 | Found on disk (relinked in place) | ~/Music/iTunes/Unknown Artist/Unknown Album/ERIC_CLOUTIER_@_RHYTHM_BURO_BD_8april_2017.mp3 |
| 3 | (none) | G2. Soma25 - Steve Bicknell - Mind Cycles - SomaLP113 |  | 1:30 | Found on disk (relinked in place) | ~/Music/iTunes/Unknown Artist/Unknown Album/G2. Soma25 - Steve Bicknell - Mind Cycles - SomaLP113.mp3 |
| 4 | (none) | mnml ssgs galcid the live set at AIR in TOKYO DEC 2015 |  | 44:17 | Found on disk (relinked in place) | ~/Music/iTunes/Unknown Artist/Unknown Album/mnml ssgs galcid the live set at AIR in TOKYO DEC 2015.mp3 |
| 5 | (none) | mnml ssgs minipods #5 Chris SSG - compound artists |  | 34:21 | Found on disk (relinked in place) | ~/Music/iTunes/Unknown Artist/Unknown Album/mnml ssgs minipods #5 Chris SSG - compound artists.mp3 |
| 6 | (none) | PRG022 - Cio D_Or - Magnetfluss EP |  | 9:36 | Found on disk (relinked in place) | ~/Music/iTunes/Unknown Artist/Unknown Album/PRG022 - Cio D_Or - Magnetfluss EP.mp3 |
| 7 | (none) | Steve Bicknell  Odyssey 2 |  | 1:30 | Found on disk (relinked in place) | ~/Music/iTunes/Unknown Artist/Unknown Album/Steve Bicknell  Odyssey 2.mp3 |
| 8 | Acid Pauli | Jorge (Satori Remix) | Bld Remixes B | 6:10 | Found on disk (relinked in place) | ~/Music/Downloaded by MediaHuman/Acid Pauli - Jorge (Satori Remix).m4a |
| 9 | Acronym | Centering | June | 8:49 | Found on disk (relinked in place) | ~/Music/iTunes/Acronym/June/1-05 Centering.aiff |
| 10 | Acronym | Realisation | June | 7:32 | Found on disk (relinked in place) | ~/Music/iTunes/Acronym/June/1-06 Realisation.aiff |
| 11 | Acronym | River Red Gum | River Red Gum | 8:25 | Found on disk (relinked in place) | ~/Music/iTunes/Acronym/River Red Gum/1-01 River Red Gum.m4a |
| 12 | Baaz | What If | Baaz | 8:11 | Found on disk (relinked in place) | ~/Music/iTunes/Baaz/Baaz/10 What If.m4a |
| 13 | Bad Dog DJs | Track 11 | Evolution of Bad Dog | 6:12 | Found on disk (relinked in place) | ~/Music/iTunes/Bad Dog DJs/Evolution of Bad Dog/11 Track 11.m4a |
| 14 | Benny Benassi | Change style | Hypnotica | 3:47 | Found on disk (relinked in place) | ~/Music/iTunes/BENNY BENASSI/Hypnotica/Change style.mp3 |
| 15 | Black Lung | Theme From The Black Lung  pt | Silent Weapons For Silent Wars | 8:00 | Found on disk (relinked in place) | ~/Music/iTunes/Black Lung/Silent Weapons For Silent Wars/Theme From The Black Lung  pt.mp3 |
| 16 | BlackStrobe | Rapture / Sister Saviour (Black Strobe Remix) | All best remix | 7:03 | Found on disk (relinked in place) | ~/Music/iTunes/BlackStrobe/All best remix/05 Rapture _ Sister Saviour (Black Strobe Remix).mp3 |
| 17 | Burger & Voigt | Wand Aus Klang | Kompakt Total 9 | 7:32 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/11 Wand Aus Klang.mp3 |
| 18 | Cerrone | Supernature '88 | The History Of The House Soun | 6:49 | Found on disk (relinked in place) | ~/Music/iTunes/Cerrone/The History Of The House Soun/04 Supernature '88.mp3 |
| 19 | Deadbeat | Teach The Devil's Son | The Echocord Sessions | 8:15 | Found on disk (relinked in place) | ~/Music/iTunes/Deadbeat/Unknown Album/Teach The Devil's Son.m4a |
| 20 | Delano Smith | This Heart (Original Mix) | Deep Fundamentals | 6:02 | Found on disk (relinked in place) | ~/Music/iTunes/Delano Smith/Deep Fundamentals/03 This Heart (Original Mix).mp3 |
| 21 | Don Williams | Orderly Kaos | Detroit Black EP | 7:52 | Found on disk (relinked in place) | ~/Music/iTunes/Don Williams/Unknown Album/Orderly Kaos.mp3 |
| 22 | Dubshape | Droplets (Early Night Mix) | Kompakt Total 9 | 7:42 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/12 Droplets (Early Night Mix).mp3 |
| 23 | Echon Club | Falter | Kompakt Total 8 Dic 2 | 5:51 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 8 Dic 2/2-05 Falter.mp3 |
| 24 | Efdemin | Acid Bells (Album Version) | Efdemin | 6:07 | Found on disk (relinked in place) | ~/Music/iTunes/Efdemin/Efdemin/04 Acid Bells (Album Version).aiff |
| 25 | Efdemin | Back To School | Efdemin | 6:04 | Found on disk (relinked in place) | ~/Music/iTunes/Apple Music/Efdemin/Efdemin/1-05 Back To School.m4p |
| 26 | Elastica | 2:1 | Trainspotting | 2:33 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Trainspotting/11 2_1.mp3 |
| 27 | Etapp Kyle | Astra | Klockworks 10 | 6:36 | Found on disk (relinked in place) | ~/Music/iTunes/Etapp Kyle/Unknown Album/Astra.m4a |
| 28 | Etapp Kyle | Aurora | Klockworks 10 | 6:30 | Found on disk (relinked in place) | ~/Music/iTunes/Etapp Kyle/Klockworks 10/1-03 Aurora.aiff |
| 29 | Etapp Kyle | Etapp Kyle with MODEL 1 (Recorded at Printworks, London) |  | 1:11:31 | Found on disk (relinked in place) | ~/Music/iTunes/Etapp Kyle/Unknown Album/Etapp Kyle with MODEL 1 (Recorded at Printworks, London).mp3 |
| 30 | Faithfull, Marianne | Come And Stay With Me | The Very Best Of Marianne Faithfull | 2:28 | Found on disk (relinked in place) | ~/Music/iTunes/Faithfull, Marianne/The Very Best Of Marianne Faithfull/02 Come And Stay With Me.mp3 |
| 31 | Faithfull, Marianne | Go Away From My World | The Very Best Of Marianne Faithfull | 2:35 | Found on disk (relinked in place) | ~/Music/iTunes/Faithfull, Marianne/The Very Best Of Marianne Faithfull/15 Go Away From My World.mp3 |
| 32 | Faithfull, Marianne | In Time Of Sorrow | The Very Best Of Marianne Faithfull | 2:25 | Found on disk (relinked in place) | ~/Music/iTunes/Faithfull, Marianne/The Very Best Of Marianne Faithfull/10 In Time Of Sorrow.mp3 |
| 33 | Fever Ray | Coconut | Fever Ray (Deluxe Edition) | 6:48 | Found on disk (relinked in place) | ~/Music/iTunes/Fever Ray/Fever Ray (Deluxe Edition)/10 Coconut.m4a |
| 34 | Fever Ray | Here Before | Fever Ray (Deluxe Edition) | 3:15 | Found on disk (relinked in place) | ~/Music/iTunes/Fever Ray/Fever Ray (Deluxe Edition)/12 Here Before.m4a |
| 35 | Fever Ray | I'm Not Done | Fever Ray (Deluxe Edition) | 4:19 | Found on disk (relinked in place) | ~/Music/iTunes/Fever Ray/Fever Ray (Deluxe Edition)/08 I'm Not Done.m4a |
| 36 | Fever Ray | Stranger Than Kindness | Fever Ray (Deluxe Edition) | 5:02 | Found on disk (relinked in place) | ~/Music/iTunes/Fever Ray/Fever Ray (Deluxe Edition)/11 Stranger Than Kindness.m4a |
| 37 | Freaky Chakra | Glimmer of Dope Theme 3 | Moonroof Operator | 8:41 | Found on disk (relinked in place) | ~/Music/iTunes/Freaky Chakra/Moonroof Operator/04 Glimmer of Dope Theme 3.mp3 |
| 38 | Freiland | Geduld | Kompakt Total 9 | 5:05 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/22 Geduld.mp3 |
| 39 | Gotye | Heart´s A Mess (Supermayer Remix) | Kompakt Total 10 | 8:13 | Found on disk (relinked in place) | ~/Music/iTunes/Gotye/Kompakt Total 10/14 Heart_s A Mess (Supermayer Remix).mp3 |
| 40 | Grace Jones | Corporate Cannibal | Hurricane | 5:53 | Found on disk (relinked in place) | ~/Music/iTunes/Grace Jones/Hurricane/03 Corporate Cannibal.mp3 |
| 41 | Gui Boratto | Anunciacion | Kompakt Total 9 | 6:15 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/16 Anunciacion.mp3 |
| 42 | Gui Boratto | Matryoshka | Speicher 55 | 8:33 | Found on disk (relinked in place) | ~/Music/iTunes/Gui Boratto/Speicher 55/01 Matryoshka.mp3 |
| 43 | Iggy Pop | Nightclubbing | Trainspotting | 4:13 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Trainspotting/06 Nightclubbing.mp3 |
| 44 | Iori | Magnetic | Dial/Magnetic | 9:56 | Found on disk (relinked in place) | ~/Music/iTunes/Iori/Dial_Magnetic/02 Magnetic.m4a |
| 45 | Joakim | Drumtrax (Radioslave Remix) | Drumtrax EP | 7:58 | Found on disk (relinked in place) | ~/Music/iTunes/Joakim/Drumtrax EP/03 Drumtrax (Radioslave Remix).mp3 |
| 46 | Jonas Bering | Can't Stop Loving You | Kompakt Total 9 | 6:00 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/13 Can't Stop Loving You.mp3 |
| 47 | Juergen Paape Feat Alison Degbe | Come Into My Life | Kompakt Total 9 | 7:30 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/04 Come Into My Life.mp3 |
| 48 | Justice | One Minute To Midnight | Cross | 3:40 | Found on disk (relinked in place) | ~/Music/iTunes/Justice/Cross/12 One Minute To Midnight.mp3 |
| 49 | Jürgen Paape | Nord | Kompakt Total 8 Dic 2 | 6:01 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 8 Dic 2/2-04 Nord.mp3 |
| 50 | Kaito | Everlasting Dub | Kompakt Total 9 | 9:39 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/19 Everlasting Dub.mp3 |
| 51 | Kompakt Koeln | Fein raus (Schaeben & Voss) | Kompakt Total 2 | 5:32 | Found on disk (relinked in place) | ~/Music/iTunes/Kompakt Koeln/Kompakt Total 2/02 Fein raus (Schaeben & Voss).mp3 |
| 52 | Kompakt Koeln | Gebr. Teichmann (Aus der Ferne) | Kompakt Total 2 | 4:10 | Found on disk (relinked in place) | ~/Music/iTunes/Kompakt Koeln/Kompakt Total 2/03 Gebr. Teichmann (Aus der Ferne).mp3 |
| 53 | Kompakt Koeln | Gilbert (Lawrence) | Kompakt Total 2 | 6:16 | Found on disk (relinked in place) | ~/Music/iTunes/Kompakt Koeln/Kompakt Total 2/04 Gilbert (Lawrence).mp3 |
| 54 | Kompakt Koeln | Lemon (Dettinger) | Kompakt Total 2 | 5:55 | Found on disk (relinked in place) | ~/Music/iTunes/Kompakt Koeln/Kompakt Total 2/05 Lemon (Dettinger).mp3 |
| 55 | Kompakt Koeln | Safety First (Sascha Funke) | Kompakt Total 2 | 5:28 | Found on disk (relinked in place) | ~/Music/iTunes/Kompakt Koeln/Kompakt Total 2/10 Safety First (Sascha Funke).mp3 |
| 56 | Kompakt Koeln | Shining Through (Dubstar) | Kompakt Total 2 | 6:30 | Found on disk (relinked in place) | ~/Music/iTunes/Kompakt Koeln/Kompakt Total 2/11 Shining Through (Dubstar).mp3 |
| 57 | Kompakt Koeln | Zu dicht dran (Reinhard Voigt) | Kompakt Total 2 | 4:49 | Found on disk (relinked in place) | ~/Music/iTunes/Kompakt Koeln/Kompakt Total 2/01 Zu dicht dran (Reinhard Voigt).mp3 |
| 58 | LCD Soundsystem | Get Innocuous! (Soulwax Remix) | A Bunch Of Stuff EP | 10:00 | Found on disk (relinked in place) | ~/Music/iTunes/LCD Soundsystem/A Bunch Of Stuff EP/02 Get Innocuous! (Soulwax Remix).mp3 |
| 59 | LCD Soundsystem | Sound Of Silver (c2 rmx rev.3) | A Bunch Of Stuff EP | 9:21 | Found on disk (relinked in place) | ~/Music/iTunes/LCD Soundsystem/A Bunch Of Stuff EP/03 Sound Of Silver (c2 rmx rev.3).mp3 |
| 60 | Manoo | Abyss | Manoo | 7:11 | Found on disk (relinked in place) | ~/Music/iTunes/Manoo/Manoo/Abyss.aiff |
| 61 | Marilyn Manson | Cake and Sodomy | Portrait of an American Family | 3:46 | Found on disk (relinked in place) | ~/Music/iTunes/Marilyn Manson/Portrait Of An American Family/02 Cake and Sodomy.mp3 |
| 62 | Marilyn Manson | Cyclops | Portrait Of An American Family | 3:32 | Found on disk (relinked in place) | ~/Music/iTunes/Marilyn Manson/Portrait Of An American Family/05 Cyclops.mp3 |
| 63 | Marilyn Manson | Lunchbox | Portrait Of An American Family | 4:32 | Found on disk (relinked in place) | ~/Music/iTunes/Marilyn Manson/Portrait Of An American Family/03 Lunchbox.mp3 |
| 64 | Massive Attack | Exchange | Mezzanine | 4:03 | Found on disk (relinked in place) | ~/Music/iTunes/Massive Attack/Mezzanine/11 Exchange.mp3 |
| 65 | Matias Aguayo | Minimal | Kompakt Total 9 | 6:33 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/05 Minimal.mp3 |
| 66 | Maxime Dangles | Tulipa | Kompakt Total 9 | 7:29 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/21 Tulipa.mp3 |
| 67 | mnml ssgs | mnml ssgs - Handmade Blend Mix | http://mnmlssg.blogspot.com | 1:17:11 | Found on disk (relinked in place) | ~/Music/iTunes/mnml ssgs/http___mnmlssg.blogspot.com/mnml ssgs - Handmade Blend Mix.mp3 |
| 68 | mnml ssgs | mnml ssgs mx12 pt3: donato dozzy @ labyrinth 2008 | http://mnmlssg.blogspot.com/ | 33:05 | Found on disk (relinked in place) | ~/Music/iTunes/mnml ssgs/http___mnmlssg.blogspot.com_/mnml ssgs mx12 pt3_ donato dozzy @ labyrinth 2008.mp3 |
| 69 | mnml ssgs | mnml ssgs mx28 - yuka | http://mnmlssg.blogspot.com | 1:12:57 | Found on disk (relinked in place) | ~/Music/iTunes/mnml ssgs/http___mnmlssg.blogspot.com/mnml ssgs mx28 - yuka.mp3 |
| 70 | mnml ssgs | mnml ssgs mx39 - donato dozzy pt 1 | http://mnmlssg.blogspot.com | 1:19:04 | Found on disk (relinked in place) | ~/Music/iTunes/mnml ssgs/http___mnmlssg.blogspot.com/mnml ssgs mx39 - donato dozzy pt 1.mp3 |
| 71 | mnml ssgs | mnml ssgs mx45: yves de mey | http://mnmlssg.blogspot.com | 1:15:58 | Found on disk (relinked in place) | ~/Music/iTunes/mnml ssgs/http___mnmlssg.blogspot.com/mnml ssgs mx45_ yves de mey.mp3 |
| 72 | mnml ssgs | mnml ssgs mx46: levon vincent - happy new year! 2010 and beyond | http://mnmlssg.blogspot.com | 1:12:48 | Found on disk (relinked in place) | ~/Music/iTunes/mnml ssgs/http___mnmlssg.blogspot.com/mnml ssgs mx46_ levon vincent - happy new year! 2010 and beyond.mp3 |
| 73 | nAX_Acid | Synthetic Nature | AC001 - Synthetic Perception | 10:47 | Found on disk (relinked in place) | ~/Music/iTunes/nAX_acid/AC001 - Synthetic Perception/01 Synthetic Nature.mp3 |
| 74 | Nicolas Stefan | Time Is Over | Kompakt Total 9 | 7:03 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/18 Time Is Over.mp3 |
| 75 | Nightguy | Pretty Face | Kompakt Total 9 | 7:43 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/15 Pretty Face.mp3 |
| 76 | Nirvana | Aero Zepplin | Incesticide | 4:41 | Found on disk (relinked in place) | ~/Music/iTunes/Nirvana/Incesticide/13 Aero Zepplin.mp3 |
| 77 | Nirvana | Aneurysm | Incesticide | 4:36 | Found on disk (relinked in place) | ~/Music/iTunes/Nirvana/Incesticide/15 Aneurysm.mp3 |
| 78 | Nirvana | Beeswax | Incesticide | 2:50 | Found on disk (relinked in place) | ~/Music/iTunes/Nirvana/Incesticide/09 Beeswax.mp3 |
| 79 | Nirvana | Dive | Incesticide | 3:56 | Found on disk (relinked in place) | ~/Music/iTunes/Nirvana/Incesticide/01 Dive.mp3 |
| 80 | Nirvana | Downer | Incesticide | 1:43 | Found on disk (relinked in place) | ~/Music/iTunes/Nirvana/Incesticide/10 Downer.mp3 |
| 81 | Nirvana | Mexican Seafood | Incesticide | 1:55 | Found on disk (relinked in place) | ~/Music/iTunes/Nirvana/Incesticide/11 Mexican Seafood.mp3 |
| 82 | Nirvana | Sliver | Incesticide | 2:16 | Found on disk (relinked in place) | ~/Music/iTunes/Nirvana/Incesticide/02 Sliver.mp3 |
| 83 | Nirvana | Stain | Incesticide | 2:40 | Found on disk (relinked in place) | ~/Music/iTunes/Nirvana/Incesticide/03 Stain.mp3 |
| 84 | Nirvana | Turnaround | Incesticide | 2:19 | Found on disk (relinked in place) | ~/Music/iTunes/Nirvana/Incesticide/05 Turnaround.mp3 |
| 85 | Pachanga Boys | Fiesta Forever | Kompakt Total 10 | 4:14 | Found on disk (relinked in place) | ~/Music/iTunes/Pachanga Boys/Kompakt Total 10/21 Fiesta Forever.mp3 |
| 86 | Peaches | Stuff Me Up (Feat Taylor Savvy | fatherfucker | 3:12 | Found on disk (relinked in place) | ~/Music/iTunes/Peaches/fatherfucker/09 Stuff Me Up (Feat Taylor Savvy.mp3 |
| 87 | Peaches | The Inch | fatherfucker | 3:21 | Found on disk (relinked in place) | ~/Music/iTunes/Peaches/fatherfucker/11 The Inch.mp3 |
| 88 | Prince of Denmark | GS | 8 (Digital Version) | 9:13 | Found on disk (relinked in place) | ~/Music/iTunes/Prince of Denmark/8 (Digital Version)/1-16 GS.mp3 |
| 89 | Retina.it | Microstruttura | http://mnmlssg.blogspot.com | 9:22 | Found on disk (relinked in place) | ~/Music/iTunes/Retina.it/http___mnmlssg.blogspot.com/Microstruttura.aiff |
| 90 | Robert Babicz | Don't Look Back | Kompakt Total 9 | 7:19 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/14 Don't Look Back.mp3 |
| 91 | Ruede Hagelstein | Detuned | In the City #3, Pt. 3 - EP | 6:39 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/In the City #3, Pt. 3 - EP/03 Detuned.m4a |
| 92 | SCSI-9 | Another Day Acid | Speicher 55 | 7:58 | Found on disk (relinked in place) | ~/Music/iTunes/SCSI-9/Speicher 55/02 Another Day Acid.mp3 |
| 93 | Sebastian Mullaert | Every Moment, I Am | Every Moment, I Am | 7:44 | Found on disk (relinked in place) | ~/Music/iTunes/Sebastian Mullaert/Every Moment, I Am/1-01 Every Moment, I Am.aiff |
| 94 | Steve Bicknell | LR 9 - A1 - S.Bicknell |  | 4:16 | Found on disk (relinked in place) | ~/Music/iTunes/Steve Bicknell/Unknown Album/LR 9 - A1 - S.Bicknell.mp3 |
| 95 | Steve Bicknell | LR 9 - B1 - S.Bicknell |  | 4:12 | Found on disk (relinked in place) | ~/Music/iTunes/Steve Bicknell/Unknown Album/LR 9 - B1 - S.Bicknell.mp3 |
| 96 | Superpitcher vs The Congosound | Say I'm Your Number One (Album Version Superpitcher Remix | Kompakt Total 9 | 8:10 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/03 Say I'm Your Number One (Album Version Superpitcher Remix.mp3 |
| 97 | Sylvester | Dance (Disco Heat) (Special 12" Disco Mix) | For Discos Only: Indie Dance Music From Fantasy & Vanguard Records (1976-1981) | 8:18 | Found on disk (relinked in place) | ~/Music/iTunes/Various Artists/For Discos Only_ Indie Dance Music From Fantasy & Vanguard Records (1976-1981)/1-18 Dance (Disco Heat) (Special 12_ Disco Mix).aiff |
| 98 | Synthek, Audiolouis | Unwise (Polar Inertia remix) | Unwise Remix Series 1 | 8:51 | Found on disk (relinked in place) | ~/Music/iTunes/Synthek, Audiolouis/Unwise Remix Series 1/03 Unwise (Polar Inertia remix).mp3 |
| 99 | The Rice Twins | The Signifier | Kompakt Total 9 | 5:59 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/17 The Signifier.mp3 |
| 100 | Thomas Fehlmann | With Wings | Kompakt Total 9 | 6:55 | Found on disk (relinked in place) | ~/Music/iTunes/Compilations/Kompakt Total 9/10 With Wings.mp3 |
| 101 | Throbbing Gristle | Careless Idle Chatter | Kreeme Horn | 17:42 | Found on disk (relinked in place) | ~/Music/iTunes/Throbbing Gristle/Kreeme Horn/01 Careless Idle Chatter.mp3 |
| 102 | Throbbing Gristle | Merely Nodding | Kreeme Horn | 14:33 | Found on disk (relinked in place) | ~/Music/iTunes/Throbbing Gristle/Kreeme Horn/02 Merely Nodding.mp3 |
| 103 | Throbbing Gristle | Raw Mode Of Life | Kreeme Horn | 8:18 | Found on disk (relinked in place) | ~/Music/iTunes/Throbbing Gristle/Kreeme Horn/03 Raw Mode Of Life.mp3 |
| 104 | Throbbing Gristle | Rumour And Dishonour | Kreeme Horn | 12:52 | Found on disk (relinked in place) | ~/Music/iTunes/Throbbing Gristle/Kreeme Horn/04 Rumour And Dishonour.mp3 |
| 105 | Throbbing Gristle | Ugliness In The Form Of Genius | Kreeme Horn | 11:37 | Found on disk (relinked in place) | ~/Music/iTunes/Throbbing Gristle/Kreeme Horn/05 Ugliness In The Form Of Genius.mp3 |
| 106 | Wata Igarashi & Voiski | Riff | 9719 EP | 6:02 | Found on disk (relinked in place) | ~/Music/iTunes/Wata Igarashi & Voiski Present WAV Wata Igarashi Voiski WAV/9719 EP/1-04 Riff.m4a |
| 107 | Ø [Phase] | Perplexed (Rødhad's Extended Mix) | Remixed | 10:15 | Found on disk (relinked in place) | ~/Music/iTunes/Ø [Phase]/Remixed/01 Perplexed (Rødhad's Extended Mix).aiff |
| 108 | (none) | Ben Drayton - Sextense 1 |  | 3:27:27 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/Ben Drayton - Sextense 1.aiff |
| 109 | (none) | Ben Drayton - Sextense 2 |  | 2:44:09 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/Ben Drayton - Sextense 2.aiff |
| 110 | (none) | Ben Drayton - Sextense 3 |  | 2:18:38 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/Ben Drayton - Sextense 3.aiff |
| 111 | (none) | suspect - minimalistix Rendered |  | 6:50 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/suspect - minimalistix Rendered.wav |
| 112 | Acid Jesus | Ultraviolet | Radiation | 11:05 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/1-04 Ultraviolet.aiff |
| 113 | Andrew Tighe | Spirits | Spirits EP | 8:04 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/1-01 Spirits.aiff |
| 114 | Birds ov Paradise | Adonis | Rainmaker | 5:37 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/1-03 Adonis.aiff |
| 115 | Birds ov Paradise | Säm | Till dig | 4:44 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/1-04 Säm.aiff |
| 116 | Blind Observatory | Over | Way Over Yonder | 6:29 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/02 Over.aiff |
| 117 | Blind Observatory | Way | Way Over Yonder | 9:39 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/01 Way.aiff |
| 118 | Dark Entries Records | Transistor Jet - Master Of The Universe (BW's f-w) | Deep Entries : Gay Electronic Excursions 1979-1985 | 6:27 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/05 Transistor Jet - Master Of The Universe (BW's f-w).aiff |
| 119 | Dorisburg | Cirkla | Irrbloss | 8:06 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/08 - Cirkla.aiff |
| 120 | Dorisburg | Dimension Sculpture | Dimension Sculpture | 7:14 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/1-01 Dimension Sculpture.aiff |
| 121 | Dorisburg | Gloson | Irrbloss | 7:35 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/05 - Gloson.aiff |
| 122 | Dorisburg | Irrbloss | Irrbloss | 7:05 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/01 - Irrbloss.aiff |
| 123 | Dorisburg | Sinai Hypnosis | Sinai Hypnosis | 9:05 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/1-01 Sinai Hypnosis.aiff |
| 124 | dubspeeka | DroneDs7 | Drone | 7:30 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/01 DroneDs7.aiff |
| 125 | Etapp Kyle | Opto | Continuum | 5:35 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/01 Opto.aiff |
| 126 | gayphextwin | inguinal | it's been awhile | 5:51 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/02 inguinal.aiff |
| 127 | Grace Jones | Feel Up (UK 12" Version) | Genius Of Time | 6:14 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/2-02 Feel Up (UK 12_ Version).aiff |
| 128 | Howling RY X Frank Wiedemann | Signs (Rødhåd Remix) | Signs Remixes | 7:52 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/1-01 Signs (Rødhåd Remix).aiff |
| 129 | Innellea | Goldschmied (Original Mix) | Taschendieb | 8:37 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/1-02 Goldschmied (Original Mix).aiff |
| 130 | L-OW | Diver (Furesshu 'Die Welle' Edit) |  | 8:35 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/Diver (Furesshu 'Die Welle' Edit).aiff |
| 131 | Larry Heard Larry Heard presents Mr. White Mr. White | The Sun Can't Compare (Long Version) | E.P. | 7:47 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/1-02 The Sun Can't Compare (Long Version).aiff |
| 132 | mnml ssgs | mnml ssgs mx44 - eric cloutier | http://mnmlssg.blogspot.com | 1:34:40 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/mnml ssgs mx44 - eric cloutier.mp3 |
| 133 | mnml ssgs | mnml ssgs mx50: peter van hoesen | http://mnmlssg.blogspot.com | 1:31:45 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/mnml ssgs mx50_ peter van hoesen.mp3 |
| 134 | natural/electronic.system. | mnml ssgs mx49: natural/electronic.system. | http://mnmlssg.blogspot.com | 1:46:52 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/mnml ssgs mx49_ natural_electronic.system..mp3 |
| 135 | NX1 | NX1 01 003 | NX1 01 | 6:34 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/03 NX1 01 003.aiff |
| 136 | Recondite | Fiery (Original) | PSY EP | 7:12 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/02 Fiery (Original).aiff |
| 137 | Reference | Ghetto Nebula | fabric 97: Tale of Us | 10:53 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/1-06 Ghetto Nebula.aiff |
| 138 | Retina.it | Macrostrutture - best at 95bpm | Strutture Ep. | 8:16 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/01 Macrostrutture.aiff |
| 139 | Rhythm & Sound | Never Tell You (Version) |  | 6:20 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/Never Tell You (Version).mp3 |
| 140 | Sebastian Mullaert | Visitor's Path | All the Keys Are Here | 7:40 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/1-03 Visitor's Path.aiff |
| 141 | Tin Man | Nonneo (Donato Dozzy Remix) | Blue Lagoon Soundtrack 3 by Margeir | 7:46 | Found on Pi share (copied to ~/Music/matches) | ~/Music/matches/1-18 Nonneo (Donato Dozzy Remix).aiff |
| 142 | Gui Boratto | Destination: Education | III | 4:37 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/Gui Boratto - Destination_ Education.aiff |
| 143 | Gui Boratto | Flying Practice | III | 4:44 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/Gui Boratto - Flying Practice.aiff |
| 144 | Gui Boratto | Soledad | III | 5:05 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/Gui Boratto - Soledad.aiff |
| 145 | Gui Boratto | Talking Truss | III | 8:02 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/Gui Boratto - Talking Truss.aiff |
| 146 | Gui Boratto | The Drill | III | 5:08 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/Gui Boratto - The Drill.aiff |
| 147 | Gui Boratto | The Third | III | 5:02 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/Gui Boratto - The Third.aiff |
| 148 | Gui Boratto | This Is Not The End feat. Luciana Villanova | III | 5:36 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/Gui Boratto - This is Not the End.aiff |
| 149 | Gui Boratto | Trap | III | 3:43 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/Gui Boratto - Trap.aiff |
| 150 | Justus Köhncke | No Thanks For The Add | Total 9 | 6:31 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/KOMPAKT - no thanks for the add - JUSTUS KO.aiff |
| 151 | LCD Soundsystem | Bye Bye Bayou | Bye Bye Bayou | 7:09 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/LCD Soundsystem - Bye Bye Bayou.aiff |
| 152 | LCD Soundsystem;Windsurf | Us V Them (Any Color U Like Remix by Windsurf) | Someone Great | 10:52 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/LCD Soundsystem - Us V Them (Any Color U Like Re.aiff |
| 153 | Massive Attack | Mezzanine | Mezzanine | 5:56 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/Massive Attack - Mezzanine.aiff |
| 154 | Massive Attack;Elizabeth Fraser | Group Four | Mezzanine | 8:12 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/Massive Attack - Group Four.aiff |
| 155 | Moloko;Francois K;Eric Kupper | Forever More (Francois K & Eric Kupper Dub Mix) | All Back to the Mine, Vol. 2: A Collection of Remixes | 7:52 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/MOLOKO - Forever More (Francois K & Eric Kupper Dub mix).aiff |
| 156 | Planetary Assault Systems (Peacefrog) | Surface Noise (Original Mix) | Berghain 03 - Len Faki | 2:30 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/Planetary Assault Systems - Surface Noise.aiff |
| 157 | Silent Servant | Untitled (A1) | Berghain 06 | 4:21 | Deezer download (FLAC to AIFF, verified) | ~/Music/matches/Silent Servant - Untitled (A1).aiff |
| 158 | (none) | Radio Rothko [Mixed by Deadbeat] |  | 1:06:48 | iCloud / Apple Music download | ~/Music/icloud_recovered/Radio Rothko [Mixed by Deadbeat].mp3 |
| 159 | (none) | Tale Of Us Mind Against - Dark Sera In Verona Dystopian |  | 1:06:52 | iCloud / Apple Music download | ~/Music/icloud_recovered/Tale Of Us Mind Against - Dark Sera In Verona Dystopian.mp3 |
| 160 | Drexciya | Lost Vessel [Re-Upload] |  | 5:48 | iCloud / Apple Music download | ~/Music/icloud_recovered/Drexciya - Lost Vessel [Re-Upload].mp3 |
| 161 | As You Like It | AYLI Podcast #64 - Aaron Davis | As You Like It Podcast | 1:11:11 | Internet download (podcast feed) | ~/Music/internet_matches/AYLI Podcast 64 - Aaron Davis.mp3 |
| 162 | Matrixxman | Dekmantel Podcast 123 - Matrixxman | Dekmantel Podcast | 1:08:12 | Internet download (podcast feed) | ~/Music/internet_matches/Dekmantel Podcast 123 - Matrixxman.mp3 |
| 163 | (none) | Electric Deluxe Podcast 159 Etapp Kyle |  | 57:52 | Internet download (SoundCloud) | ~/Music/internet_matches/Electric Deluxe Podcast 159 Etapp Kyle.m4a |
| 164 | (none) | Meta Etcetera live  Monsta Gras 2017 (part 1 of 3) |  | 1:04:13 | Internet download (SoundCloud) | ~/Music/internet_matches/Meta Etcetera live  Monsta Gras 2017 (part 1 of 3).m4a |
| 165 | (none) | Meta Etcetera live  Monsta Gras 2017 (part 3 of 3) |  | 1:20:49 | Internet download (SoundCloud) | ~/Music/internet_matches/Meta Etcetera live  Monsta Gras 2017 (part 3 of 3).m4a |
| 166 | (none) | Meta Etcetera on FBI Radio Sunset with Simon Caldwell 10-4-2017 |  | 41:38 | Internet download (SoundCloud) | ~/Music/internet_matches/Meta Etcetera on FBI Radio Sunset with Simon Caldwell 10-4-2017.m4a |
| 167 | (none) | MODULAR EXPANSION PODCAST 038 NESS |  | 1:01:20 | Internet download (SoundCloud) | ~/Music/internet_matches/MODULAR EXPANSION PODCAST 038 NESS.m4a |
| 168 | (none) | parabel-podcast-17-swedish-naan-boys |  | 59:05 | Internet download (SoundCloud) | ~/Music/internet_matches/parabel-podcast-17-swedish-naan-boys.m4a |
| 169 | (none) | SubFM Roko AP 090814 |  | 42:35 | Internet download (SoundCloud) | ~/Music/internet_matches/SubFM Roko AP 090814.m4a |
| 170 | (none) | THRMMIX2DSS320 |  | 1:09:39 | Internet download (SoundCloud) | ~/Music/internet_matches/DSS 005  Théorème.m4a |
| 171 | Cio D`Or | tapentum lucidum  | Mix  | 59:44 | Internet download (SoundCloud) | ~/Music/internet_matches/Cio DOr - XLR8R 434 Podcast - Tapentum Lucidum.m4a |
| 172 | Etapp Kyle | Electric Deluxe Podcast 159 |  | 57:52 | Internet download (SoundCloud) | ~/Music/internet_matches/Electric Deluxe Podcast 159 Etapp Kyle.m4a |
| 173 | Giorgio Gigli | Smoke Machine Podcast 015 Giorgio Gigli |  | 1:04:26 | Internet download (SoundCloud) | ~/Music/internet_matches/Smoke Machine Podcast 015 Giorgio Gigli.m4a |
| 174 | Jane Fitz, Eric Cloutier | Live at The Pickle Factory : 30.06.2017 | Jane Fitz B2B Eric Cloutier - All Vinyl, All Night | 3:01:27 | Internet download (SoundCloud) | ~/Music/internet_matches/Jane Fitz & Eric Cloutier - B2B Live at The Pickle Factory  30.06.2017.m4a |
| 175 | Steve Bicknell | RA.582 Steve Bicknell - 2017.07.24 | Resident Advisor podcast | 59:40 | Internet download (SoundCloud) | ~/Music/internet_matches/RA.582 Steve Bicknell (1).m4a |
| 176 | Steve Bicknell | Steve Bicknell Boiler Room Berlin DJ Set |  | 1:00:57 | Internet download (SoundCloud) | ~/Music/internet_matches/Steve Bicknell - Steve Bicknell Boiler Room Berlin DJ Set.m4a |
| 177 | Steve Bicknell | TW022 - Steve Bicknell |  | 1:12:23 | Internet download (SoundCloud) | ~/Music/internet_matches/Steve Bicknell - TW022 - Steve Bicknell.mp3 |
| 178 | Valerio Gomez de Ayala | Valerio Gomez de Ayala @ BPM Park - 04.06.16, Roma  | Dj set | 1:04:43 | Internet download (SoundCloud) | ~/Music/internet_matches/Valerio Gomez de Ayala  BPM Park - 04.06.16 Roma.m4a |
| 179 | Valerio Gomez de Ayala | Valerio Gomez de Ayala @ BPM Park - 04.06.16, Roma  | Dj set | 1:04:43 | Internet download (SoundCloud) | ~/Music/internet_matches/Valerio Gomez de Ayala  BPM Park - 04.06.16 Roma.m4a |
| 180 | Various Artists | Reactor Room 0.6 | Reactor Room 0.6 | 1:01:53 | Internet download (SoundCloud) | ~/Music/internet_matches/Reactor Room 0.6 _ Dub Techno   Ambient Mix.m4a |
| 181 | Ben Drayton | DownLowDisco-obscene-session-house-of-mince-feat-ben-drayton |  | 1:15:27 | Internet download (Mixcloud) | ~/Music/internet_matches/Ben Drayton - DownLowDisco-obscene-session-house-of-mince-feat-ben-drayton.m4a |
| 182 | (none) | Dystopian Soundscapes DS003 [ambient dub techno] |  | 21:51 | Internet download (YouTube) | ~/Music/internet_matches/Dystopian Soundscapes DS003 [ambient dub techno].m4a |
| 183 | (none) | Interstellar Serenity [Dub Techno Set] |  | 1:29:55 | Internet download (YouTube) | ~/Music/internet_matches/Interstellar Serenity [Dub Techno Set].m4a |
| 184 | (none) | John Osborn Live @ Dommune |  | 52:23 | Internet download (YouTube) | ~/Music/internet_matches/John Osborn Live @ Dommune.m4a |
| 185 | (none) | Neel×DOMMUNE |  | 2:28:44 | Internet download (YouTube) | ~/Music/internet_matches/Neel×DOMMUNE.m4a |
| 186 | John Osborn, Chris SSG | Live @ Dommune 08.04.2015 | Dommune | 2:49:41 | Internet download (hearthis.at) | ~/Music/internet_matches/John Osborn, Chris SSG - chris ssgs mnml - Live @ Dommune 08.04.2015.mp3 |
| 187 | Chris SSG | Chris SSG | Electronic Explorations - 390 | 1:54:23 | Internet Archive (Wayback Machine original mp3) | ~/Music/internet_matches/Chris SSG - Chris SSG mnml.mp3 |
