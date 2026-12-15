![Logo](https://raw.githubusercontent.com/jjjonesjr33/ha_petlibro/master/docs/media/logo.png)

---
# PETLIBRO integration for Home Assistant
[![version][versionbadge]][versionlink] [![release][releasebadge]][releaselink] [![community][communitybadge]][communitylink] [![hainstall][hainstallbadge]][hainstall] [![starsbadge][starsbadge]][stars] [![hacs_badge][hacsbadge]][hacs]

## Supporting the development
[![sponsor][sponsorbadge]][sponsorlink] [![discord][discordsponsorbadge]][discordsponsorlink] [![discord][discordbadge]][discordlink] [![patreon][patreonbadge]][patreonlink] [![kofibadge][kofibadge]][kofi] [![BuyMeCoffee][buymecoffeebadge]][buymecoffee] [![PayPal][paypalbadge]][paypal]

If you enjoy this integration and want to support its development, please consider backing the [co-developers][developerslink]. On the [discussions board][developerslink], you’ll find their support links along with direct links to their GitHub profiles.

[![Developers][developersbadge]][developerslink] [![JJJonesJr33][JJJonesJr33badge]][JJJonesJr33link] [![C4-Dimitri][C4-Dimitribadge]][C4-Dimitrilink] [![FeliGoblin][FeliGoblinbadge]][FeliGoblinlink]

---

> [!IMPORTANT]  
> Before setting up the integration in Home Assistant, be sure to review the [Account Management](https://github.com/jjjonesjr33/petlibro/wiki/PetLibro-Account-Management) and [Password Limitations](https://github.com/jjjonesjr33/petlibro/wiki/PetLibro-Password-Limitation) sections in the wiki. This will help ensure a smooth and successful setup process.
---

### Account Integration
#### Manage your Petlibro account directly within Home Assistant

* View account information (email, username, region, subscription status)
* Update profile details
* Configure time zone and language preferences
* Manage linked devices at the account level
* Access support and diagnostic information
* Options Flow in Home Assistant (⚙️ Configure button) for account settings

### Supported Devices
#### This has been reworked to work with the following devices

### Feeders
* Granary Smart Feeder (PLAF103) | Version 2
* Space Smart Feeder (PLAF107)
* Air Smart Feeder (PLAF108)
* Polar Wet Food Feeder (PLAF109)
* Granary Smart Camera Feeder (PLAF203)
* Granary 2 Vision (PLAF205)
* One RFID Smart Feeder (PLAF301)

### Fountains
* Dockstream Smart Fountain (PLWF105)
* Dockstream RFID Smart Fountain (PLWF305)
* Dockstream 2 Smart Fountain | Plug-In Model (PLWF106) 
* Dockstream 2 Smart Fountain | Cordless Model (PLWF116)

### Litter Boxes
* Luma Smart Litter Box (PLLB001)

### Pending Device(s)

### Some Devices / May or may not work as intended

* If you have a device that you would like added please issue a [request](https://github.com/jjjonesjr33/petlibro/issues/new/choose).

### Local motion detection (Granary Smart Camera Feeder, PLAF203)
The feeder's own motion detection runs in the PETLIBRO cloud and often reports nothing. Local motion detection works on the camera stream the integration already provides: while it is on, Home Assistant takes one still from the feeder's camera entity every few seconds and compares it with the previous one. A change in the lower part of the picture (around the bowl) is confirmed with three more stills taken about 1.5 s apart: the scene must have changed in structure and still be changing a few seconds later. A brightness change, a dropped kibble or an emptied bowl therefore does not count; a pet moving at the bowl does. Everything runs locally (Pillow, no extra packages), costing a few milliseconds of CPU per still.

Entities (off by default; the camera entity must exist, i.e. camera streaming enabled in the integration options):
* **Local Motion Detection** (switch): turns the detection on or off. It is switched off automatically when the camera is switched off, and cannot be turned on while the camera is off. No stills are taken while the camera is off or outside its schedule.
* **Local Motion** (binary sensor, motion): on when motion is confirmed, off after three stills without change. Attribute `last_motion`.
* **Local Motion Poll Interval** (number, 5-300 s, default 10): time between stills.
* **Local Motion Cooldown** (number, 0-3600 s, default 120): after a confirmed motion, no new motion is evaluated for this long (the sensor stays on while the scene keeps changing).
* **Local Motion Sensitivity** (select: low / medium / high, default medium): how large a change must be.

Settings are stored by Home Assistant and survive restarts.

**Snapshots.** For every confirmed motion up to three JPEG stills are saved (the first change and the two burst stills that differ most from the picture before) to `<config>/media/petlibro/<serial>/` as `YYYYmmdd-HHMMSS-N.jpg` (local time).
* **Last Motion Snapshot** (image): the newest snapshot. Attributes `snapshots` (number of stored files) and `event_snapshots` (file names of the latest event). The **Local Motion** binary sensor has the attribute `last_snapshot` (file name).
* **Recent Motion Event 1–6** (image, disabled by default): the first snapshot of each of the six most recent events, newest first. Enable them to build a gallery on a dashboard.
* **Local Motion Snapshot Retention** (number, 0-365 days, default 14, 0 = keep forever): older snapshots are deleted. Independently, the oldest snapshots are deleted when a feeder's snapshots exceed 500 MB. Clean-up runs at start-up and hourly, and only ever deletes snapshot files directly in the feeder's folder.
* Media browser: **PETLIBRO** → feeder → day → snapshots (newest first). The files are served only to logged-in users (`/api/petlibro/snapshots/<serial>/<file>`).

# Have questions, or need support?
> [!TIP]
>* Most answers can be found in our [Wiki](https://github.com/jjjonesjr33/petlibro/wiki)
> and if they can't, try the [Discussions](https://github.com/jjjonesjr33/petlibro/discussions)
>* Or get ahold of me via direct message on [Discord](https://discord.com/invite/3hkWMry) - `Jamie Jones Jr` / `jjjonesjr33` previously  `JJJonesJr33#0001`

#### Also if you want to check out all the other things I do follow me on my [**Socials**](https://jjjonesjr33.com/).
[![Socials][socialsbadge]][socialslink]

# In Development
#### This is still a WIP integration, features may or may not be removed at any time. If you have suggestions please let me know.
> [!NOTE]
  >* Tracking RFID per pet intance eat/drink - (PLWF305) - API Information gathered, working on implementation.
  >* Live camera feed for Granary Smart Camera Feeder (PLAF203) and Granary 2 Vision (PLAF205) - Currently missing the API to setup live stream. Seems to connect via Kalay TUTK, if you have any experience integrating with this platform, please reach out to help us implement this. The Kalay/TUTK credential layer (userToken, appTutkUrl, cameraAuthInfo) is now exposed as attributes on the Wi-Fi SSID sensor for Granary 2 Vision for anyone wanting to build an external bridge.
  >* The Granary Smart Camera Feeder exposes the TUTK/Kalay camera credentials (`camera_id`, `camera_auth_info`, `tutk_user_token`, `tutk_app_url`) as sensor attributes. These can be used with external TUTK clients (e.g. go2rtc) to stream the feed locally.

# NOTICE
#### Alpha/Beta state notice for this plugin:
> [!WARNING]
>* When setting up for the first time, please sign in and allow 1-5 minutes for the login process and data retrieval to complete. If you do not see all the sensors and controls listed, you may need to refresh your web browser's cache.
>* I recommend performing a full reboot of Home Assistant to ensure you are logged in and that the add-on has refreshed the data without any errors. 
>* The addon is programmed to update every 60 seconds.

## Troubleshooting
To troubleshoot your Home Assistant instance, you can add the following configuration to your configuration.yaml file:

```yaml
logger:
  default: warning  # Default log level for all components
  logs:
    custom_components.petlibro: debug    # Enable debug logging for your component
```

## Installation (Automatic)
> [!IMPORTANT]
> This is a HACS custom integration — not a Home Assistant Add-on. Don't try to add this repository as an add-on in Home Assistant.
> 
> The IMHO simplest way to install this integration is via the two buttons below ('_OPEN HACS REPOSITORY ON MY HA_' and '_ADD INTEGRATION TO MY HA_').


### Via [HACS](https://hacs.xyz/)
<a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=jjjonesjr33&repository=petlibro&category=integration" target="_blank"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open your Home Assistant instance and open a repository inside the Home Assistant Community Store." /></a>

## Configuration
<a href="https://my.home-assistant.io/redirect/config_flow_start/?domain=petlibro" target="_blank"><img src="https://my.home-assistant.io/badges/config_flow_start.svg" alt="Open your Home Assistant instance and start setting up a new integration." /></a>

- Enter your credentials.

  > Only one account can be logged in at the same time.
  >
  > If you to want to keep your phone's app connected, create another account for this integration and share your device(s) to it.
  
## Installation (Manual)

1. **Download the latest release**  
   - Visit: https://github.com/jjjonesjr33/petlibro/releases  
   - Download the newest `.zip` file.

2. **Extract the ZIP file**  
   - Open or extract the downloaded archive using your file manager.

3. **Locate the integration folder**  
   - Inside the extracted files, find:  
     `custom_components/petlibro`

4. **Copy the Petlibro folder to Home Assistant**  
   - Place the folder into your Home Assistant config directory so the final path becomes:  
     ```
     config/custom_components/petlibro
     ```

5. **Restart Home Assistant**  
   - Go to: *Settings → System → Restart*  
   - Or restart the container/service manually.

6. **Verify installation**  
   - Navigate to *Settings → Devices & Services* and check that **Petlibro** appears.

---
## Star History

[![Star History Chart](https://star-history.dera.page/svg?repos=jjjonesjr33/petlibro&type=Date&theme=dark)](https://star-history.dera.page/#jjjonesjr33/petlibro&Date)

[stars]: https://github.com/jjjonesjr33/petlibro/stargazers
[starsbadge]: https://img.shields.io/github/stars/jjjonesjr33/petlibro?style=for-the-badge&logo=data:image/svg+xml;base64,PHN2ZyByb2xlPSJpbWciIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyIgdmlld0JveD0iMCAwIDE2IDE2Ij48cGF0aCBzdHlsZT0iZmlsbDojY2NjY2NjIiBkPSJNOCAuMjVhLjc1Ljc1IDAgMCAxIC42NzMuNDE4bDEuODgyIDMuODE1IDQuMjEuNjEyYS43NS43NSAwIDAgMSAuNDE2IDEuMjc5bC0zLjA0NiAyLjk3LjcxOSA0LjE5MmEuNzUxLjc1MSAwIDAgMS0xLjA4OC43OTFMOCAxMi4zNDdsLTMuNzY2IDEuOThhLjc1Ljc1IDAgMCAxLTEuMDg4LS43OWwuNzItNC4xOTRMLjgxOCA2LjM3NGEuNzUuNzUgMCAwIDEgLjQxNi0xLjI4bDQuMjEtLjYxMUw3LjMyNy42NjhBLjc1Ljc1IDAgMCAxIDggLjI1Wm0wIDIuNDQ1TDYuNjE1IDUuNWEuNzUuNzUgMCAwIDEtLjU2NC40MWwtMy4wOTcuNDUgMi4yNCAyLjE4NGEuNzUuNzUgMCAwIDEgLjIxNi42NjRsLS41MjggMy4wODQgMi43NjktMS40NTZhLjc1Ljc1IDAgMCAxIC42OTggMGwyLjc3IDEuNDU2LS41My0zLjA4NGEuNzUuNzUgMCAwIDEgLjIxNi0uNjY0bDIuMjQtMi4xODMtMy4wOTYtLjQ1YS43NS43NSAwIDAgMS0uNTY0LS40MUw4IDIuNjk0WiI+PC9wYXRoPjwvc3ZnPg==&label=Stars&color=ffffff

[hacs]: https://hacs.xyz
[hacsbadge]: https://img.shields.io/badge/HACS-Custom-black.svg?style=for-the-badge&logo=homeassistantcommunitystore&logoColor=ccc

[hainstall]: https://my.home-assistant.io/redirect/config_flow_start/?domain=petlibro
[hainstallbadge]: https://img.shields.io/badge/dynamic/json?style=for-the-badge&logo=home-assistant&logoColor=ccc&label=usage&suffix=%20installs&cacheSeconds=15600&url=https://analytics.home-assistant.io/custom_integrations.json&query=$.petlibro.total

[versionlink]: https://github.com/jjjonesjr33/petlibro/releases
[versionbadge]: https://img.shields.io/github/manifest-json/v/jjjonesjr33/petlibro?filename=custom_components%2Fpetlibro%2Fmanifest.json&color=slateblue&style=for-the-badge

[releaselink]: https://github.com/jjjonesjr33/petlibro/releases
[releasebadge]: https://img.shields.io/github/v/release/jjjonesjr33/petlibro?style=for-the-badge&logo=github&logoColor=ccc

[communitylink]: https://community.home-assistant.io/t/petlibro-cloud-integration-non-tuya-wip/759978
[communitybadge]: https://img.shields.io/static/v1.svg?label=Community&message=Forum&color=41bdf5&logo=HomeAssistant&logoColor=white&style=for-the-badge

[developerslink]: https://github.com/jjjonesjr33/petlibro/discussions/56
[developersbadge]: https://img.shields.io/badge/Support%20a%20Developer-❤️-black?style=for-the-badge

[sponsorlink]: https://github.com/sponsors/jjjonesjr33
[sponsorbadge]: https://img.shields.io/badge/Become%20a%20Sponsor-GitHub-black?style=for-the-badge&logo=github&logoColor=white

[sponsorslink]: https://github.com/sponsors/jjjonesjr33
[sponsorsbadge]: https://img.shields.io/github/sponsors/jjjonesjr33?label=Sponsors&style=for-the-badge&logo=github&logoColor=ccc

[patreonlink]: https://www.patreon.com/c/JamieJonesJr
[patreonbadge]: https://img.shields.io/badge/Patreon-F96854?style=for-the-badge&logo=patreon&logoColor=white

[kofi]: https://ko-fi.com/jamiejonesjr
[kofibadge]: https://img.shields.io/badge/Ko--fi-FF5E5B?style=for-the-badge&logo=kofi&logoColor=ffffff

[buymecoffee]: https://www.buymeacoffee.com/jamiejonesjr
[buymecoffeebadge]: https://img.shields.io/badge/buy%20me%20a-coffee-yellow.svg?style=for-the-badge&logo=buymeacoffee&logoColor=ccc

[paypal]: https://paypal.me/jjjonesjr33
[paypalbadge]: https://img.shields.io/badge/paypal-me-blue.svg?style=for-the-badge&logo=paypal&logoColor=ccc

[discordsponsorlink]: https://discord.com/servers/jones-inc-541574294656909312
[discordsponsorbadge]: https://img.shields.io/badge/Support%20on-Discord-5865F2?style=for-the-badge&logo=discord&logoColor=white

[discordlink]: https://discord.com/invite/3hkWMry
[discordbadge]: https://img.shields.io/discord/541574294656909312?style=for-the-badge&logo=discord&logoColor=white&color=5865F2

[socialslink]: https://jjjonesjr33.com
[socialsbadge]: https://img.shields.io/badge/Socials-JJJonesJr33-black?style=for-the-badge&logo=rss&logoColor=white

[JJJonesJr33link]: https://github.com/jjjonesjr33
[JJJonesJr33badge]: https://img.shields.io/badge/JJJonesJr33-GitHub-blue?style=for-the-badge&logo=github&logoColor=white

[C4-Dimitrilink]: https://github.com/C4-Dimitri
[C4-Dimitribadge]: https://img.shields.io/badge/C4%20Dimitri-GitHub-red?style=for-the-badge&logo=github&logoColor=white

[FeliGoblinlink]: https://github.com/FeliGoblin
[FeliGoblinbadge]: https://img.shields.io/badge/FeliGoblin-GitHub-green?style=for-the-badge&logo=github&logoColor=white
