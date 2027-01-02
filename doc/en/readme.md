# Advanced Audio Themes

This add-on provides an immersive audio experience for NVDA screen reader users by playing sounds for various UI events. It allows for the creation, installation, and customization of audio themes, enhancing the auditory feedback from the user interface.

## Features

- **Audio effects:** Plays sounds for UI events such as focusing on controls, navigating lists, and more.
- **3D Audio:** Utilizes Steam Audio to provide 3D positional audio, giving a sense of where controls are on the screen.
- **Advanced Audio DSP:** Real-time audio processing including Bass Boost, Noise Gate, Silence Trimming, Smart Volume Normalization, and Smooth Envelopes.
- **Audio Ducking:** Automatically lowers theme volume when NVDA speaks to ensure speech clarity.
- **Reverb:** Adds reverb effects to the audio for a more immersive experience.
- **Customizable Themes:** Allows users to create, install, and switch between different audio themes.
- **Audio Themes Studio V2:** A built-in tool to create new audio themes or edit existing ones directly from the microphone or via drag & drop.
- **Extended Audio Formats:** Built-in FFmpeg support for MP3, FLAC, OGG, M4A, and more.
- **Advanced Typing Sounds:** Simulates physical keyboard typing with spatial audio positioning, dynamic velocity volume adjustments, and smart key mapping for special keys (Enter, Backspace, Space, Shift, Ctrl, Alt).
- **Context-Aware Typing:** Option to restrict typing sounds to play only within editable text fields.
- **Smart Progress Bars:** Dynamic pitch shifting for progress bars (higher pitch = higher percentage).
- **First/Last Item Detection:** Plays a specific bump sound when reaching the boundary of a list or menu.
- **Audio Beacon / Sonar:** Drop a spatial audio beacon at any location on the screen and navigate around to hear real-time sonar pings guiding you relative to the beacon.
- **Advanced Navigation:** Integrated SentenceNav and BrowserNav engines for seamless text and web navigation without conflicting arrow keys.
- **Navigation Layer:** Press NVDA+Win+N to enter a fast navigation mode where arrow keys move by sentences, paragraphs, or other elements without holding modifiers.
- **Cloud Theme Store:** Download, preview, and install community-created themes directly from within the Audio Themes Studio.
- **App-Specific Profiles:** Automatically switch to a specific audio theme and typing sound pack based on the active application.
- **System Status Sounds:** Plays audio cues for system-level events such as AC power changes, battery status, USB device connection, and network connectivity.
- **Emoji Enhancement:** Full emoji detection engine with CLDR-based categorization (9 categories), customizable sounds per category, speech prefix/suffix insertion, and per-emoji or per-block repeat modes.
- **Clipboard Announcements:** Audio and speech feedback for clipboard operations (Copy, Cut, Paste, Select All, Undo, Redo, Paste Plain Text) with per-action customization and configurable delay.

## Development & Credits

The development and consolidation of this add-on began in early May (specifically May 3, 2026) exclusively by **Hassan AlBarshoumy**.

All code refactoring, structural consolidations, and GUI integrations (including the Audio Themes Studio V2 and unified Settings dialogs) were performed to ensure maximum stability and compatibility with NVDA 2026.1+.

**Main Developer and Consolidator:**
* Hassan AlBarshoumy

**Credits & Acknowledgments:**
This add-on heavily benefited from the merging and development of previous open-source projects in the NVDA community. Special thanks to the original developers:
* **Ahmed Sami:** Original developer of the navSounds (Navigation Sound Effects) add-on and for his contributions.
* **Musharraf Omer:** Original developer of the Audio Themes 3D add-on.
* **Tony Malykh:** Original developer of the Earcons and Speech Rules, BrowserNav, SentenceNav, and TextNav add-ons.
* **Austin Hicks & Bryan Smart:** Original developers of the Unspoken add-on.

**Contact & Updates:** [https://t.me/HassanAlBarshoumy](https://t.me/HassanAlBarshoumy)

## Installation

1. Download the latest release of the add-on from Hassan's official channel.
2. Open the downloaded `.nvda-addon` file.
3. NVDA will ask you to confirm the installation. Choose "Yes".
4. Restart NVDA to complete the installation.

## How to Use

### Enabling/Disabling Audio Themes

You can enable or disable the audio themes feature in NVDA's settings:

1. Open the NVDA menu (NVDA+N).
2. Go to "Preferences" -> "Settings".
3. In the settings dialog, select the "Audio Themes" category.
4. Check or uncheck the "Enable audio themes" checkbox.

### Selecting and Managing Themes

- **About a theme:** Click the "About" button to see information about the selected theme.

### Settings Tabs Overview

The Advanced Audio Themes settings panel contains several tabs to customize every aspect of the audio experience. The first tab, **Basic**, is described first below; the tabs after it are the advanced tabs of the add-on. Below is a deep dive into every available option:

#### The Basic tab: the first tab

This is the tab the settings dialog opens on. It holds the eight controls most days need, and nothing else; the other thirteen tabs are unchanged and hold everything else. Every control carries one line saying what you will hear, and the controls are grouped by when you hear them, not by the name of the feature behind them.

- **The sound as a whole**
  - **Enable audio themes:** unchecked, the add-on goes silent and NVDA speaks with its own voice alone.
  - **Select theme:** the set of sounds that gives every element its own voice.
  - **Audio themes volume:** how loud the add-on's sounds are, apart from the speech; it does nothing while the sounds follow the speech volume.
- **What you hear while you move**
  - **Play a sound for every role inside documents and web pages:** a different sound for each element: button, link, check box, heading.
  - **Play theme sounds during arrow navigation:** a short tone with every line you move through with the arrow keys.
  - **Play theme sounds when hovering with the mouse:** a tone when the mouse rests on an element, instead of reading its name.
- **What you hear while you read and write**
  - **Speak roles during say all:** theme sounds keep playing while NVDA reads a page straight through.
  - **Enable typing sounds:** a soft click with every letter, and a different tone for Space and Enter.

At the top of the tab there is one line: "Eight controls, one line each on what you will hear. Everything else is in the tabs that follow."

The page adds no setting of its own: every control here is the same setting as the one on its advanced tab, with the same configuration key, the same default and the same behaviour. Changing a value here changes it there, and the advanced tab shows what the basic page set.

At the end of the page there is a **Simple setup guide** button, and under it one line saying that the guide asks one question about each of these eight controls and sets them as you answer.

##### The simple setup guide

The guide is a dialog of its own, and its title is the button's name. It asks you about the eight controls one at a time, in the order the Basic tab shows them, and in words about the sound you will hear rather than the name of the setting. Each answer is applied the moment you choose it, and you hear the sound that answer produces, so you judge it by ear instead of by description.

How it opens:

1. From the **Simple setup guide** button at the end of the Basic tab.
2. By itself, once, on the first start after the add-on is installed, and never again on its own. The fact that it opened is stored in NVDA's base configuration, so switching to another profile does not bring it back.

How many questions it asks:

- Eight, one for each control. The theme question is skipped when only one theme is installed, so the guide asks seven.
- If you answer No to "Do you want the add-on to make sounds alongside NVDA?", the guide stops at that question and goes straight to the summary.

How you move through it:

- The first step is a welcome that says how many questions there are; press **Start**.
- Every question is a group of choices, and the question is the group's label, so NVDA reads it when the focus lands on the group. The Up and Down arrows move between the answers, and choosing one applies it at once.
- **Next** is the dialog's default button, so Enter moves on from anywhere. **Back** returns to any earlier question with the answer you gave still chosen.
- On the last step **Done** saves and closes, and **Open settings** saves, closes and opens the add-on's settings dialog.

How you cancel and put everything back:

- Escape, the **Cancel** button, or closing the window puts all eight values back to what they were when the guide opened, and says so. Nothing is saved until you press **Done** or **Open settings**.

What the summary says:

- One line for each of the eight controls: its short name and the value in effect. Then a line saying that these are the eight controls of the Basic tab in NVDA's settings, and that any of them can be changed there.

Worth knowing:

- The volume question offers four degrees: Very quiet, Quiet, Medium and Loud. If the slider sits between two of them, the step tells you the current value out of 100 and points at the nearest degree.
- When an answer turns a sound off, the guide says what you will not hear.
- If the active theme has no file for the sound a preview should play, the guide says so, and the answer is applied all the same.
- If the settings cannot be saved, the guide stays on the summary and says that nothing was changed.

#### 1. General Tab
- **Enable audio themes:** Master toggle to turn the audio themes engine on or off.
- **Select theme:** Dropdown to choose the active audio theme from installed themes.
- **Optional sounds:** Opens the optional sound packs that can be downloaded for this add-on, and says how many are available.
- **Audio quality:** One of three presets for the processing a theme's sounds go through. **Light** turns 3D audio, reverb, smart volume, smooth envelope, noise gate, bass boost and silence trimming off, which is the lightest on a slow machine. **Medium** turns smart volume, smooth envelope and silence trimming on. **Full** turns everything on, including 3D audio and reverb.
- **Audio beacon shortcut:** Which key sets an audio beacon: NVDA+Alt+B, which keeps NVDA+Shift+B for NVDA's battery report; NVDA+Shift+B, which replaces the battery report; or no shortcut, in which case the command layer sets the beacon.
- **About / Remove / Add New:** Manage your themes. You can install new themes from `.atp` or `.zip` files.
- **Theme Store:** Opens the built-in store to download community-created themes.
- **Theme Studio:** Opens the studio to edit or remix the currently selected theme.
- **Preview:** Plays a sequence of sample sounds from the active theme.
- **Play sounds in 3D mode:** Enables spatial audio processing.
- **Speak roles:** Toggle whether NVDA speaks control roles (like "button", "link").
- **Speak roles during say all:** Toggle role speaking during continuous reading. You can use the "Select Roles..." button to specify exactly which roles to speak.
- **Use speech synthesizer volume:** Links the theme volume to NVDA's voice volume. Disable this to use the manual slider.
- **Audio Ducking:** Lowers the volume of background audio when NVDA speaks. You can choose which categories of sound to duck and set the ducked volume percentage.
- **Fallback behaviors:** Define what happens when a sound is missing for a specific role or a first/last item (e.g., play silence, play a custom sound, or play the first available sound).
- **State sounds suppress the role sound:** If an element has a state sound (e.g., checked box), it will prevent the role sound from playing to avoid audio clutter.
- **Play a sound for every role inside documents and web pages:** Off by default. When it is on, every control role NVDA announces inside a document or a web page plays its theme sound, not only headings. A role the theme has no file for borrows its family's sound (a toggle button plays the button sound); roles with no family, such as static text, tables and regions, stay silent, and the theme report says how many there are. The container roles (document, paragraph, section, text frame, pane, window, application and unknown) follow "Silence theme sounds for container elements": with that option on, which is the default, they make no sound. Lists, tables, groups, regions, articles, landmarks, forms, menus and dialogs are not containers and keep their own sound. The option works whether the "Earcons and Speech Rules" engine is on or off, and a change takes effect on the next element without restarting NVDA.
- **Application Blacklist:** A comma-separated list of application executables where audio themes should be completely disabled. You can also customize which specific sound categories are suppressed in these apps.
- **Reload a theme sound when its file changes on disk:** A sound you replace or delete in the theme folder stops or changes within a couple of seconds, without restarting NVDA.
- **Prepare theme sounds in the background after a theme is loaded:** Decodes the theme's sounds right after the theme loads, on its own thread, so the first sound you hear does not wait for the decoder.
- **Convert theme sounds that need FFmpeg into WAV or FLAC files on disk:** Rewrites the sounds in the theme folder that only FFmpeg can decode into WAV or FLAC, so they play without FFmpeg from then on. The conversion itself still needs FFmpeg.
- **Typing Sounds:** Enable typewriter or mechanical keyboard sounds. Options include spatial typing (simulating physical keyboard positions), smart spatial mapping, restricting sounds to edit boxes, selecting sound packs, and adjusting volume. **Typing sound source:** pick what plays: the selected pack (the default), the theme's own typing sounds, or theme sounds first with the pack filling the rest. Imported packs are stored in `audio-themes-typing-sounds` inside your NVDA configuration folder, so they survive add-on updates.
- **Configuration Management:** Check for updates, include beta releases, and Export/Import your entire configuration (including themes, rules, and sounds) to a single `.atcfg` file.

#### 2. Audio Engine Tab
- **Smart Volume Normalization:** Dynamically adjusts quiet and loud sounds to a consistent level.
- **Smooth Envelope:** Applies micro fade-ins and fade-outs to prevent audio popping or clicking.
- **Smooth 3D Panning:** Creates a glide effect when objects move across the screen rather than jumping instantly.
- **RAM Caching:** Loads sounds into memory for zero-latency playback.
- **Trim Silence:** Automatically removes silent gaps at the beginning and end of audio files based on a customizable threshold.
- **Noise Gate:** Eliminates low-level background hiss from poorly recorded audio themes. Includes Threshold, Attack, and Release sliders.
- **Bass Boost:** Enhances low frequencies to give sounds more punch. Includes Gain and Cutoff frequency sliders.
- **Audio Output Mode:** Switch between full 3D Spatial (Stereo) and Centered (Mono) audio.
- **Progress Bar Spatial Audio:** Choose whether progress bars pan from left to right based on their progress percentage, or based on their physical location on the screen. Also includes a toggle to shift the pitch higher as the progress increases, and a **pan range** slider that sets how far the sound travels across the stereo field.

#### 3. Reverb Tab
Simulates environmental acoustics to make sounds feel like they are played in a physical room.
- **Enable Reverb:** Master toggle for environmental effects.
- **Room Size:** Adjusts the perceived size of the virtual room.
- **Damping:** Controls how quickly high frequencies are absorbed (simulating soft vs. hard walls).
- **Wet Level / Dry Level:** Balances the amount of processed reverb vs the original clean sound.
- **Width:** Adjusts the stereo spread of the reverb tail.

#### 4. Audio Formats Tab
- **Use FFmpeg:** Enables support for compressed audio formats like MP3, FLAC, M4A, and OGG.
- **FFmpeg Status:** Shows if FFmpeg is installed. If not, a button is provided to automatically download and extract it (~110MB).
- **Convert theme sounds:** The three controls under FFmpeg. **Target format** chooses WAV, which plays everywhere, or FLAC, which is lossless and smaller. **Convert all theme sounds now** rewrites every sound in the theme folder that needs FFmpeg. The text under them says which formats play natively (WAV, OGG, MP3 and FLAC) and which need FFmpeg (M4A, AAC, OPUS, WMA, MP2 and AC3), and that a converted file is rewritten inside its theme folder, so FFmpeg is no longer needed for it.

#### 5. Earcons & Speech Rules Tab
A powerful rules engine for phonetic pronunciation and custom state sounds.
- **Rules List:** Displays all active rules filtered by category (Role, State, Text, Character, etc.).
- **Rule Editor:** When adding or editing a rule, you can define:
  - **Pattern / Frenzy Value:** The regex pattern, role, or state to match.
  - **Action Type:** Choose to play a built-in wave, a custom wav file, a beep, adjust prosody (pitch/rate), replace text, or do nothing.
  - **Speech Action:** Decide whether NVDA should keep the original text, edit the spoken text, or be completely silenced when the rule matches.
  - **Audio Adjustments:** Volume slider, start/end trim offsets (in milliseconds), tone/duration for beeps.
  - **Filters:** Restrict the rule to specific applications, window titles, or website URLs (Regex supported).
- **Batch Operations:** Export/Import rule dictionaries, enable/disable all rules, or test rules directly from the interface.

#### 6. Miscellaneous Tab
Advanced configuration for navigation modules.
- **Sentence Navigation (Alt+Arrows):** Adjust chime volumes for paragraph boundaries, toggle formatting announcements, configure Wikipedia reference skipping, adjust sentence reconstruction across paragraphs, and define custom sentence/phrase breaking punctuation characters.
- **Text Navigation (Alt+Shift+Arrows):** Adjust crackle volume and configure end-of-text chime behaviors.
- **Advanced Browser Navigation (BrowserNav):** Adjust crackling and beeping volumes during QuickSearch navigation, and skip clutter chime volume.
- **Browser navigation engine:** How the sounds of Browse mode are triggered. **Event-driven** plays the sound when the move happens, and is the default. **Polling timer** is the older way, which checks the position on a timer.
- **Same-element sound suppression:** How long, in milliseconds, the same element is kept from playing its sound again (0 turns it off), for a page that announces the same element twice.
- **Navigation Layer (NVDA+Windows+N):** Configure auto-exit timeouts, layer action sounds, pass-through keys, and toggle specific navigation modes on or off.

#### 7. Speech Order Tab
- **Global announcement format:** Change how NVDA reads elements globally (e.g., Default: Name -> Role -> State, or State -> Role -> Name).
- **Per-role customization:** Use the search box to find specific roles (like Checkbox or Link) and assign a unique announcement format just for them.

#### 8. App Profiles Tab
- Automatically switch audio experiences based on the active application.
- **Add Profile:** Enter an application executable (e.g., `chrome.exe` or `devenv.exe`) and assign a specific Audio Theme and/or Typing Sound Pack that will activate instantly when you switch to that app.

#### 9. QuickSearch & Bookmarks Tab
- Manage domain-specific navigation rules for web browsing.
- Assign keystrokes (like J or K) to quickly jump to specific elements (QuickJump), automatically skip cluttered menus (SkipClutter), or execute custom Python scripts (Script bookmarks) on specific websites.

#### 10. First/Last Item Tab
- **Enable first/last item detection:** Plays a unique bump sound when you reach the top or bottom of a list, menu, or treeview.
- **Detection scope:** Apply this universally to all roles, or selectively to specific roles (using the Select Roles button).
- **Solo items behavior:** Decide if items that are the only element in a list should be treated as the first item, the last item, or ignored completely.

#### 11. System Status Tab
- **Enable system status sounds:** Master toggle for all hardware/system event audio cues.
- **USB Monitoring:** Toggle monitoring of USB connections (keyboards, flash drives, etc.) and storage mount events.
- **Events:** Individual toggles to enable or disable specific event notifications like Battery charging/discharging, Power state changes, and Network connectivity changes.

#### 12. Clipboard Tab
- **Enable clipboard announcements:** Master toggle for audio and speech feedback on clipboard actions.
- **Announcement Mode:** Choose between "Speech and Sound", "Speech only", or "Sound only".
- **Sound volume:** Adjust the volume of clipboard action sounds.
- **Announcement delay (ms):** Fine-tune the delay before the announcement plays (0-500ms).
- **Per-Action Settings:** A detailed list of all clipboard actions (Copy, Cut, Paste, Select All, Undo, Redo, Paste Plain Text, Alternate Redo) where you can individually enable/disable each action, toggle its sound, toggle its speech, and set custom announcement text.

#### 13. Emoji Tab
- **Enable emoji sounds and speech prefix:** Master toggle for the entire emoji enhancement system.
- **Sound Settings:**
  - **Play sound when emoji is encountered:** Toggle emoji sounds.
  - **Sound position:** Choose when the sound plays: Before emoji, After emoji, Before and after, or No sound.
  - **Sound repeat:** Play the sound once per individual emoji character, or once per text block.
  - **Volume:** Adjust emoji sound volume (0-100%).
  - **Delay before/after sound (ms):** Fine-tune timing of emoji sounds.
- **Speech Prefix Settings:**
  - **Speak prefix text before emoji descriptions:** Toggle the spoken prefix.
  - **Prefix text:** The word spoken before the emoji description (default: "emoji").
  - **Suffix text:** The word spoken after the emoji description.
  - **Prefix position:** Choose where the prefix appears: Before, After, Both, or None.
  - **Prefix repeat:** Speak once per emoji character, or once per text block.
- **Category-based sounds:** Each of the 9 CLDR emoji categories (Smileys, People, Animals, Food, Travel, Activities, Objects, Symbols, Flags) has its own toggle and can have a unique sound file in your theme folder.
- **Suppress role sound when emoji is present:** Prevents the UI role sound from playing when the focused element contains emojis.
- **Emoji blacklist:** Exclude specific emojis from triggering sounds.
- **Custom descriptions:** Override the default emoji description with your own text (JSON format).

### Using the Audio Themes Studio V2

The Audio Themes Studio allows you to create and edit audio themes. To open the studio:

1. Open the NVDA menu (NVDA+N).
2. Select "Audio Themes Studio".

In the studio, you can:

- **Create a new audio theme:** This will guide you through the process of creating a new theme from scratch.
- **Customize an existing audio theme:** Select this option to modify the sounds of an installed theme.
- **Record from Microphone:** You can now natively record your voice or any sound directly from your microphone to be assigned to a UI event!
- **Drag & Drop:** You can drag and drop audio files directly into the Studio window to assign them rapidly.
- **Cloud Theme Store:** Browse, preview, and download community-created themes directly within the Studio, without needing external browsers.

### Exporting Your Theme

After creating or editing a theme, you can export it as an `.atp` file to share it with others. You can find the export option in the editing screen.

## Advanced Rules & Phonetic Punctuation

Earcons and Speech Rules allow NVDA to play earcons as well as other speech effects, such as prosody changes.

### Usage
1. Make sure the add-on is enabled. Press NVDA+Alt+P to toggle it.
2. Rules can be configured via a dialog box in NVDA preferences menu.
3. By default you will have a set of predefined audio rules.
4. The rules are saved in a file called `earconsAndSpeechRules.json` in your NVDA user configuration directory.

### State Verbosity
The add-on includes a feature that allows you to mute and hide the speech or sounds for states that might cause constant annoyance (e.g., the "expanded" or "not selected" states).
To utilize this feature:
1. Go to the Speech Rules settings and edit the state you wish to mute.
2. Check the option labeled **"Suppress state clutter"**.
3. Now you can use the quick shortcut to toggle the verbosity level whenever you want.
* You can toggle this option either via the layer shortcut **(NVDA+Shift+A then s)** or via the direct shortcut **(NVDA+Alt+[)**.
* When you reduce the verbosity, any state for which you have enabled this option will be muted. When you increase the verbosity back, the add-on will return to reading all states normally.

## Advanced Features & Secrets

A set of highly advanced features are integrated into this add-on which might not be obvious at first glance:

### 1. Navigation Layer
- **Shortcut:** `NVDA+Win+N`
- **Description:** A highly optimized, isolated navigation environment designed to accelerate text and web browsing. Once entered, you are freed from holding modifier keys like `Alt` or `Shift`. You can navigate effortlessly using just the arrow keys, reducing finger strain and speeding up your workflow.

#### Layer Controls
| Key | Action |
| --- | ------ |
| **Left Arrow** | Previous navigation mode |
| **Right Arrow** | Next navigation mode |
| **Up Arrow** | Move to previous item in current mode |
| **Down Arrow** | Move to next item in current mode |
| **C** | Copy the text of the current unit to the clipboard |
| **S** | Spell out the text of the current unit letter by letter |
| **Escape** | Exit the navigation layer and return to normal operation |

#### All 27 Navigation Modes
The 27 modes are split into two groups: **text modes** (navigate by reading units) and **web element modes** (jump to specific HTML elements). You cycle through all enabled modes using Left/Right arrows.

**Text Modes (move with Up and Down):**
1. **Character** — Navigate one character at a time (Up and Down send Left and Right)
2. **Word** — Navigate one word at a time
3. **Line** — Navigate one line at a time
4. **Sentence** — Navigate one sentence at a time
5. **Paragraph** — Navigate one paragraph at a time

**Web Element Modes (Up and Down send NVDA's quick-nav key):**
6. **Heading** (`H`) — Jump between headings of all levels
7. **Link** (`K`) — Jump between links
8. **Unvisited Link** (`U`) — Jump between unvisited links only
9. **Visited Link** (`V`) — Jump between visited links only
10. **Form Field** (`F`) — Jump between form fields (input, select, textarea)
11. **Button** (`B`) — Jump between buttons
12. **Edit Field** (`E`) — Jump between editable text fields
13. **Check Box** (`X`) — Jump between check boxes
14. **Combo Box** (`C`) — Jump between combo boxes / drop-down lists
15. **Radio Button** (`R`) — Jump between radio buttons
16. **Image** (`G`) — Jump between images and graphics
17. **List** (`L`) — Jump between HTML lists
18. **List Item** (`I`) — Jump between individual list items
19. **Table** (`T`) — Jump between HTML tables
20. **Frame** (`M`) — Jump between frames and iframes
21. **Article** (`A`) — Jump between article elements
22. **Landmark** (`D`) — Jump between ARIA landmark regions
23. **Separator** (`S`) — Jump between separators / horizontal rules
24. **Quote** (`Q`) — Jump between block quotes
25. **Object** (`O`) — Jump between embedded objects (Flash, Java, etc.)
26. **Text Block** (`N`) — Jump between text blocks
27. **Search** (`F3`) — Jump between search / find-in-page inputs

> **Note:** When a web element mode is selected, pressing Up/Down arrows sends the corresponding quick-nav key (e.g. `H` for headings, `K` for links), causing NVDA to jump to the previous/next matching element in the page. This is identical to pressing those keys in NVDA's browse mode, but without needing to hold a modifier.

#### Smart Features & Customization
- **Auto-Exit (Timeout):** If left idle for 10 seconds, the layer automatically exits with a soft audio cue so you are never trapped inside.
- **Key Pass-through:** Pressing any key not bound to the layer (e.g., Windows key) will immediately exit the layer and pass the keypress to the OS seamlessly.
- **Full Customization (the Miscellaneous tab in settings):** You can enable or disable any of the 27 modes to keep your mode-cycling clutter-free, adjust layer timeout, and configure action sounds.

### 2. Audio Sonar
- **Shortcut:** `NVDA+Alt+R` (or `NVDA+Shift+A` then `r`)
- **Description:** An incredible feature that sweeps the entire active window, collects all controls inside it (buttons, lists, texts), and rapidly plays their associated sounds from left to right in 3D space. This gives you a sonic "picture" of the window's layout and how populated it is!

### 3. Audio Beacon
- **Shortcut:** `NVDA+Shift+B` (or `NVDA+Shift+A` then `a`)
> **Note:** `NVDA+Shift+B` is NVDA's standard battery status command in all keyboard layouts. If you use this shortcut for battery announcements, use the alternative sequence `NVDA+Shift+A` then `a` to activate the beacon instead.
- **Description:** You can "drop" an audio beacon at the current navigator object's location. This is useful to mark an object and track it contextually during an Audio Sonar sweep.

### 4. Audio Themes Command Layer
- **Shortcut:** `NVDA+Shift+A`
- **Description:** Instead of memorizing dozens of shortcuts, enter this layer and press a single key to execute a command:
  - `t` : Toggle Audio Themes on/off.
  - `p` : Toggle Earcons & Speech Rules.
  - `n` and `b` : Next/Previous Theme.
  - `Up Arrow` and `Down Arrow` : Increase/Decrease theme volume.
  - `s` : Toggle State Verbosity.
  - `o` : Rapidly cycle Speech Order (e.g. Name then Role, or Role then Name).
  - `c` : Speak current heading level.
  - `y` : Cycle through themes.
  - `i` : Cycle through typing sounds.
  - `u` : Toggle typing sounds.
  - `h` : Help.

### 5. 3D Object Reporting
- **Shortcut:** `NVDA+Tab`
- **Description:** Reports the current object under the cursor, but perfectly maps its 3D spatial audio coordinates so you can hear its exact physical location on your screen relative to the center.

### 6. System Tray Integration
- **Description:** The add-on injects quick-access options directly into NVDA's System Tray menu. You can right-click the NVDA icon next to the clock on your taskbar to instantly access the "Audio Themes Studio" or toggle the themes on/off without needing to open the full preferences dialog.

### 7. System Status Sounds
- **Description:** Plays audio cues for system-level events such as USB device plug/unplug, AC power changes, battery status, network connectivity, and system sleep/wake. All events are monitored through Windows native notifications (no polling).
- **Events:**
  - **AC Power Connected/Disconnected:** Plays a sound when you plug or unplug your laptop power cord.
  - **Battery Low/Critical/Full:** Plays threshold-based alerts when battery level drops below configurable percentages, or when fully charged.
  - **USB Device Plug/Unplug:** Detects any USB device connection or removal (keyboards, mice, flash drives, etc.).
  - **Storage Volume Mount/Unmount:** Detects drive letter assignment for flash drives, external hard drives, and SD cards.
  - **Network Connect/Disconnect:** Checks connectivity status at configurable intervals and plays sound on state changes.
  - **System Wake/Sleep:** Plays sounds when the computer resumes from or enters sleep mode.
- **Custom Sounds:** Place `.wav` files in your theme folder with these names:
  `sys_ac_plug.wav`, `sys_ac_unplug.wav`, `sys_battery_low.wav`, `sys_battery_critical.wav`, `sys_battery_full.wav`, `sys_usb_plug.wav`, `sys_usb_unplug.wav`, `sys_volume_plug.wav`, `sys_volume_unplug.wav`, `sys_network_connect.wav`, `sys_network_disconnect.wav`, `sys_wake.wav`, `sys_sleep.wav`
- **Configuration:** Open NVDA Settings -> Advanced Audio Themes -> "System Status" tab to enable/disable individual events, adjust volume, and set battery thresholds.

## Keyboard Shortcuts

| Key | Action |
| --- | ------ |
| **NVDA+Alt+N** | Toggle Audio Themes on/off. Press twice quickly to toggle Typing Sounds. |
| **NVDA+Alt+T** | Cycle through available Audio Themes. |
| **NVDA+Alt+Y** | Cycle through available Typing Sound packs. |
| **NVDA+Alt+K** | Toggle Typing Sounds on/off. |
| **NVDA+Alt+R** | Audio Sonar: Sweeps the active window to create an audio map of its elements. |
| **NVDA+Shift+B** | Drop/Remove an Audio Beacon at the current navigator object. |
| **NVDA+Shift+A** | Enter Audio Themes Command Layer (press this, then: h for help, t to toggle, p for rules, n/b for next/prev theme, up/down arrows for volume, y/i/u to cycle/toggle themes/typing, a/r for beacon/sonar, s for verbosity, c for heading, o for order). |
| **NVDA+Alt+P** | Toggle earcons and sound speech rules add-on. |
| **NVDA+Alt+[** | Toggle concise state reporting mode (State Verbosity). |
| **NVDA+H** | Speak current heading level. |
| **NVDA+Tab** | Report the object under the cursor with full 3D audio coordinates. |
| **NVDA+Alt+S** | Speak current sentence (SentenceNav). |
| **Alt+Arrows** | Advanced Sentence Navigation. |
| **Alt+Windows+Arrows** | Advanced Phrase Navigation. |
| **Alt+Shift+Arrows** | Advanced Paragraph Navigation. |
| **NVDA+Alt+Arrows** | Advanced Web Navigation (BrowserNav). |
| **Ctrl+Alt+J** | QuickSpeak: speaks according to the BrowserNav QuickSpeak bookmark (browse mode only). |
| **NVDA+Win+N** | Toggle Navigation Layer (fast navigation without modifiers). |
| **Ctrl+C / X / V** | Copy, Cut, and Paste with audio announcements. |
| **Ctrl+A** | Select All with audio announcement. |
| **Ctrl+Z / Y** | Undo and Redo with audio announcements. |
| **Ctrl+Shift+V** | Paste plain text with audio announcement. |
| **Ctrl+Shift+Z** | Alternate redo with audio announcement. |

## Compatibility & Requirements
- **NVDA Version:** Requires NVDA 2026.1.0 or later.
- **Last Tested NVDA Version:** 2027.1.0
- **Operating System:** Windows 10 or Windows 11.

## Source Code & Repository
You can view the source code, report issues, or contribute to the project on GitHub:
[Advanced Audio Themes Repository](https://github.com/HassanAlBarshoumy/advanced_audio_themes)

## Change Log

### Version 10.0 to 10.22

- **Version 10.22 to 10.15:** The add-on no longer swallows a key and no longer blocks inside the keyboard hook: NVDA's own verdict passes through, and a dialog's second Tab arrives again. The patch that recovers NVDA's gesture handler is fixed with it.
- **Version 10.14:** An update no longer deletes your work: the uninstall task that ran on every upgrade removed the whole audio-themes folder, so themes you built or downloaded and packs you imported went with it. Your themes, sound packs and settings now stay where they are.
- **Version 10.13:** The Basic tab of the settings opens again. The guide and the page kept the value addonHandler.initTranslation() returns, which is None, instead of the translation function it installs, so asking for a string raised TypeError.
- **Version 10.12:** The setup guide fits on a small screen or at a large text scale: the words of a step scroll and the buttons stay below them, so Done is always reachable.
- **Version 10.11:** The download is smaller again: the package no longer carries the repository's own tooling scripts, and the installed add-on is unchanged.
- **Version 10.10:** The setup guide speaks each step after the focus has moved, so the welcome and the summary are no longer cut off after their first line, and a save that fails leaves you on the summary instead of the middle of the questions.
- **Version 10.9:** A published version is never rebuilt, so the checksum the add-on store verifies always matches the file that was published.
- **Version 10.8:** The folder watch that reloads a theme when its sounds change now notices a new or removed sound on Windows too.
- **Version 10.7:** A new setup guide walks the eight controls of the Basic tab one question at a time, in your own words: each answer is applied at once and you hear the sound it produces, the keyboard is enough, Escape puts every setting back, and a summary at the end says what was set.
- **Version 10.3:** Disabling or reloading the add-on no longer leaves NVDA with a keyboard or speech that stopped responding: each patch is now put back on its own, and a patch that cannot be restored is reported.
- **Version 10.2:** "Play a sound for every role inside documents and web pages" now works with the Earcons and Speech Rules engine on as well as off, and a change takes effect on the next element without restarting NVDA.
- **Version 10.1:** Audio conversion is bit-faithful: a FLAC file that peaked above 1.0 is written back inside the valid range, and the one-step loss on every converted file is gone.
- **Version 10.0:** The audio engine is built from the Steam Audio source with only the functions this add-on uses: phonon.dll drops from 50.50 MiB to 5.56 MiB, and the sound is unchanged.

### Version 9.49
- **Speech Compatibility Fix:** Fixed an error that could stop speech when another NVDA component or add-on triggered speech while phonetic punctuation was active. The speech pass-through passed the symbol level in a way that conflicts with NVDA's own function signature, which raised an error instead of speaking. The symbol level is now passed positionally, exactly as NVDA expects.
- **Sound Reliability Fix:** The theme, clipboard, typing and system-status sounds now create the audio player on demand, just like the main navigation sounds. If the player had not been created yet (for example when the add-on loaded without an active theme, or after the audio device had to be rebuilt), these four sounds stayed silent until a navigation sound happened to occur. Each of them now starts the player itself.
- **Removal Safety:** Turning the add-on off now cancels every piece of work it had scheduled. Three timers (the navigation layer timeout, the deferred system-status monitor and the delayed clipboard announcement) could previously still fire after the add-on was unloaded, which could produce a late sound or message, or restart the system-status monitor after it had been stopped. They are all cancelled on unload, and the navigation-layer timer no longer keeps NVDA alive while it waits.
- **Security Fix:** The FFmpeg download now validates the downloaded archive before extracting it, using the same protection as theme and sound-pack installation. A tampered archive could previously write files outside the download folder or fill the disk. It is now rejected.
- **Cleanup:** Removed two unused imports from the installer. No feature or gesture was removed.

### Version 9.48
- **Critical Install Fix:** Fixed a crash that occurred during every installation and update. The installer checked a property that NVDA does not provide on add-ons (`isPendingRemove`), which raised an error. NVDA treats any such error as a failed installation and removes the add-on again, so the add-on could be uninstalled immediately after being installed. The check now uses the supported API and can never abort an install.
- **Install Robustness:** Theme migration during installation is now fully protected. An unreadable theme folder, a read-only configuration directory or a failure while listing add-ons can no longer make the installation fail and undo itself.
- **Conflict Detection Restored:** The add-on conflict warning (Navigation Sound Effects, SentenceNav, BrowserNav, Earcons and Speech Rules, and older Audio Themes versions) now works again, including the "Remove selected" button, which had been silently inactive.
- **Cleanup:** Removed an unused import, an unused global declaration and a stray text-formatting prefix. No feature or gesture was removed.

### Version 9.46
- **Crash Fixes:** Fixed the phonetic-punctuation pass-through regex cache, which kept a stale pattern after loading rules; the update check, which compared version tags containing non-numeric parts (such as `9.46-beta`) as the oldest possible version and could pick an older release; and the pronunciation sound player, which could fail on a malformed request.
- **Dead Code Removed:** Removed more than fifty unused imports, unused local variables and unused exception bindings, plus ten never-executed code branches, two unreachable dialog methods and one unused Windows UI Automation import in advanced browser navigation. No feature or gesture was removed.
- **Default Settings:** The configuration defaults shipped with the add-on now match the configuration specification exactly: volumes, audio ducking, typing-sound options, category lists, first/last detection roles and the reverb defaults.
- **Build and Release:** Builds run only on demand from GitHub Actions and always publish their own GitHub Release, and unused build files no longer ship inside the package.

### Version 9.45
- **Studio "Import Folder" Fixed:** Importing a folder of sounds into the Audio Themes Studio did nothing - the handler raised `NameError` on the first file whose name matched a known role. The role name lookup is now imported correctly.
- **Menu/Tray Toggle Fixed:** Turning the add-on on from its menu or tray item raised an error before the confirmation was spoken. Enabling and disabling now both announce correctly.
- **Settings Data Loss Fixed:** Opening and saving the settings dialog silently reset five settings to their defaults: audio-ducking categories, disabled-apps suppressed categories, first/last detection roles, role announcement formats and app profiles. All five now keep the values you saved.
- **Default Settings:** The configuration defaults shipped with the add-on now match the maintainer's tuned setup: volumes, audio ducking off by default, reverb defaults, typing-sound options and category lists.
- **Smaller Download:** The add-on package is 51.7% smaller (30.6 MiB), thanks to LZMA compression, de-duplicated wave packs and removal of the unused 32-bit audio engine. No feature or sound was removed.
- **Performance:** The 3D sonar sweep now runs on its own short-lived thread instead of occupying the only sound worker, so theme sounds are no longer delayed or dropped while a sweep is running.
- **Build and Release:** Builds run only on GitHub Actions (the build script refuses to run locally), and every build on `master` publishes or refreshes its own GitHub Release automatically.

### Version 9.44
- **Native WAV Decoding for Every Format:** Theme and typing sounds now decode natively at any sample rate (11025, 22050, 48000, 96000 Hz) and any bit depth (8/16/24/32-bit PCM, IEEE float, MS ADPCM, A-law, mu-law). Before, only 16-bit 44100 Hz files played and every other file was silent.
- **FLAC Support:** Any theme sound can be converted to FLAC or WAV from the Audio Formats tab, FLAC files play natively, and the settings previews handle FLAC too.
- **Stereo and Reverb Fixed:** Enabling reverb no longer collapses sounds to the centre; left/right placement is preserved, and mono output mode now applies to the dry signal only, leaving the reverb stereo.
- **Quick Navigation Sounds:** Quick-navigation sounds now match the element navigation actually lands on. E and F play the sound of the real landed control (search field, editable combo box, checkbox), B distinguishes toggle, menu, split and drop-down buttons, and the previously silent unvisited-link, non-heading, quote and annotation keys now play.
- **Navigation Sounds (borrowed from NavigationSounds):** Added mouse-hover sounds with an adjustable delay, an arrow-navigation sound toggle, "speak states" suppression (a state that has its own sound is not also spoken) and event-driven browse-mode sounds played as you move, without the previous 250 ms polling delay.
- **Say All:** Theme sounds now play during Say All, controlled by the "Speak roles during say all" option.
- **Import Hardening:** Importing a theme, typing-sound pack or `.atcfg` configuration is now protected against path traversal and zip bombs (entry count, total size and per-file size limits).
- **Emoji:** Emoji detection now covers basic-plane emoji such as the sun and heart symbols, custom per-emoji descriptions are applied again, and emoji-in-name role suppression works.
- **Resilience:** Focus sounds are no longer lost when another add-on briefly stalls NVDA's main thread, and menu buttons keep their sound after such a stall.
- **Configuration Robustness:** Settings edited outside the dialog (raw "True"/"False" strings, missing keys) no longer break or reset add-on options, and the advanced browser navigation (BrowserNav) volumes in the Misc tab are retained when the dialog is reopened.
- **Build and Release:** The add-on is built on GitHub Actions and published as a GitHub Release from a single command.

### Version 9.40
- **Startup Stability:** Fixed an event handler registered at `postNvdaStartup` that could be registered more than once per session.
- **Configuration Caching:** The system status monitor and the speech and sound hot paths now read cached configuration instead of touching the config file on every event.
- **Performance and Thread Safety:** Cached the blacklisted-roles list, added locks around the typing-sound, audio-ducking and suppressed-category caches, cached the beeper output device, and cached the sentence-navigation chime volumes.

### Version 9.39
- **Command Layer Help:** Added (F1) to open the help file in the user's own language and (h) to list every command available in the command layer, plus an introductory message when the layer opens.
- **Crash Fixes:** Fixed three failures where the format, role and "other" rule collections were treated as a single rule object instead of a list.
- **File Handle Leak:** Fixed a leaked file handle when playing phonetic and pronunciation wave files.
- **Typing Sounds:** Sped up typing-sound playback by caching the directory check and bounding the typing-sound cache.
- **Performance and Stability:** A broad pass of hot-path caching, thread-safety, queueing and memory fixes.

### Version 9.38
- **NVDAExtensionGlobalPlugin Compatibility:** Resolved the "inputCore.manager.executeGesture manager has also been patched" warning by deferring the `executeGesture` patch to `postNVDAStartup`, so both add-ons coexist without conflict. Also patched `NVDAExtensionGlobalPlugin.speechEx._myGetTextInfoSpeech` and `SayAllHandler._getTextInfoSpeech` for blank detection during arrow-key and SayAll navigation.
- **Blank Rule Fix:** Fixed the BLANK announcement rule (`OtherRule.BLANK` with `builtInWave`) to work during arrow-key text navigation in addition to Tab navigation. The comparison-based blank detection now properly identifies blank lines via `suppressBlanks=True/False` comparison instead of simple string stripping.
- **Navigation Layer Sentence Fix:** Fixed the up-arrow in sentence navigation mode — `_suppressAllGestures` was blocking `getScript` from finding the sentence movement script during `_sendNormalKey`.
- **BrowserNav Crash Guard:** Wrapped the `self.selection = selection` call in `caretMovementWithAutoSkip` in a `try/except RuntimeError` to prevent crashes when the underlying IAccessible object becomes invalid during DOM updates.
- **Input Gestures:** Added direct keyboard shortcuts for Emoji toggle (`NVDA+Alt+E`) and Clipboard toggle (`NVDA+Alt+C`) — previously only accessible through the Audio Themes Command Layer.
- **Performance:** Removed all debug logging from `commands.py` (PpWaveFileCommand/PpChainCommand) and `frenzy.py` (blank detection), eliminating WARNING-level spam from the NVDA log during normal usage.

### Version 9.34
- **Critical Bug Fix — Gesture Binding Corruption:** Fixed a severe issue where all addon and user-assigned keyboard shortcuts (e.g. `NVDA+Alt+P` from NVDAExtensionGlobalPlugin) would break and disappear from the Input Gestures dialog after opening and closing either the Audio Themes Command Layer (`NVDA+Shift+A`) or the Navigation Layer (`NVDA+Win+N`). The root cause was `clearGestureBindings()` + `_rebindInstanceGestures()` being called on every layer deactivation, which wiped all entries from NVDA's internal `boundGestures` map. Replaced with targeted `removeGestureBinding()` calls per-layer and a suppression flag for gesture execution — `boundGestures` is never touched during layer open/close cycles.
- **Navigation Layer Documentation:** Expanded the Navigation Layer section in this readme to include a complete reference table of all layer controls and a detailed list of all 27 navigation modes with descriptions.
- **Startup Logging:** Added an INFO-level log entry at add-on initialization to record the loaded version in the NVDA log.

### Version 9.33
- **Emoji Enhancement Engine:** A brand-new emoji detection and enhancement system powered by Unicode CLDR data. Emojis are automatically detected in speech and can play unique sounds per category (Smileys, People, Animals, Food, Travel, Activities, Objects, Symbols, Flags). Includes configurable speech prefix/suffix, per-emoji or per-block repeat, volume control, delay timing, category-based toggles, blacklisting, custom descriptions, and role sound suppression. Full settings GUI with a dedicated "Emoji" tab.
- **Clipboard Announcements:** A new clipboard feedback system that plays sounds and speaks confirmations for Copy, Cut, Paste, Select All, Undo, Redo, and Paste Plain Text. Each action can be individually configured with custom announcement text, toggled sound/speech, and adjustable delay. Full settings GUI with a dedicated "Clipboard" tab.
- **New Built-in Theme:** Added the "HAS Future Sound" audio theme with a fresh set of modern sounds.
- **ZIP Theme Import Fix:** Fixed a bug where importing a ZIP theme without an `info.json` file would leave a UUID-named folder instead of using the theme's filename.
- **System Status Hardening:** Extensive Win32 fixes for 64-bit systems including proper `argtypes` for all user32 functions, correct `DEV_BROADCAST_VOLUME` struct usage, and reliable device notification registration.
- **Performance:** Optimized emoji and symbol processing with CLDR index caching for near-zero overhead.
- **Input Gestures:** 6 scripts that previously had no default gestures now appear in NVDA's Input Gestures dialog, allowing users to assign custom shortcuts.

### Version 9.32
- **System Status Sounds:** Added a completely new module to monitor and play sounds for system-level events (USB plug/unplug, AC power changes, battery status, network connectivity, and system wake/sleep) using native Windows notifications for zero lag.
- **Audio DSP Enhancements:** Completely rewrote the Bass Boost (Low-shelf filter) and Noise Gate algorithms to support correct attack/release times and improved sound quality. Added a full UI in the settings panel to control these DSP effects.
- **3D Spatial Audio Fixes:** Resolved an issue causing lag in 3D audio playback for progress bars.

### Version 9.30 - 9.31
- **Universal First/Last Item Detection:** Added support for first/last item detection for *all* NVDA roles, instead of just lists and menus.
- **Advanced Detection Modes:** Introduced 3 detection modes (smart, strict, any_sibling) with multi-hop traversal to guarantee accurate detection of the first and last elements even in complex web layouts.

### Version 9.27 - 9.28
- **Role vs State Sounds Priority:** Fixed an issue where state sounds (like "checked") were wrongly suppressing role sounds (like "checkbox").
- **Fallback Behaviors:** Added custom fallback settings for first/last item sounds, allowing users to select custom sounds or bypass missing roles.
- **Heading Support:** Added support for Heading levels 7, 8, and 9.

### Version 9.23 - 9.26
- **Sentence Navigation Fixes:** Fixed a bug causing NVDA to endlessly repeat sentences when reading Arabic text in VirtualBuffers.
- **NVDA 2026.2 Compatibility:** Migrated to the new `NVDAHelper.localLib.generateBeep` API to resolve deprecation warnings and ensure stability on future NVDA versions.
- **Auto-Update Fix:** Resolved a critical freeze in NVDA during the auto-update download process.

### Version 9.21 - 9.22
- **Import Enhancements:** Added support for importing uncompressed folders as themes, and a dialog to choose between importing a folder or ZIP/.atp file.
- **Auto-Update & Pre-release:** Added checkboxes in the General tab to handle auto-updates and opt into pre-release beta builds.

### Version 9.20
- **Settings UI Optimization:** Major performance improvements to the Settings dialog. Replaced slow grids with fast ListCtrls and implemented lazy-loading for all heavy tabs.
- **Theme Caching:** Cached installed themes to reduce file I/O on startup.

### Version 9.11 - 9.13
- **Conflict Detection:** Added a smart startup dialog that detects conflicting NVDA add-ons (like older audio themes plugins) and allows the user to disable or uninstall them safely.

### Version 9.4 - 9.10
- **Native MP3 Decoding:** Integrated libmpg123 for fast, native MP3 decoding without relying entirely on FFmpeg.
- **Audio Processing Pipeline:** Added OGG RAM caching, 24-bit WAV support, and completely migrated audio DSP features (SmartVolume, Envelope, TrimSilence) to the new pipeline.
- **Translations:** Completed 100% full localization for Arabic, Spanish, Italian, Russian, German, and Chinese.

## Translators

- **Arabic:** Hassan AlBarshoumy
- **Spanish:** Hassan AlBarshoumy, Luis Carlos González Morales
- **Italian:** Christian Cantelmi, Ciro Cantelmi
- **Russian:** Valentin Kupriyanov
- **Chinese:** Cary-rowen, Jerry
- **German:** René L

## Support

For any issues, requests, or bug reports, please refer to the official contact point:
**[Hassan AlBarshoumy's Telegram](https://t.me/HassanAlBarshoumy)**
