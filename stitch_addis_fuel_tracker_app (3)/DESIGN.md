---
name: High-Legibility Civic Utility
colors:
  surface: '#faf8ff'
  surface-dim: '#d2d9f4'
  surface-bright: '#faf8ff'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#f2f3ff'
  surface-container: '#eaedff'
  surface-container-high: '#e2e7ff'
  surface-container-highest: '#dae2fd'
  on-surface: '#131b2e'
  on-surface-variant: '#44474f'
  inverse-surface: '#283044'
  inverse-on-surface: '#eef0ff'
  outline: '#747780'
  outline-variant: '#c4c6d0'
  surface-tint: '#465e8e'
  primary: '#00173b'
  on-primary: '#ffffff'
  primary-container: '#0f2c59'
  on-primary-container: '#7c94c8'
  inverse-primary: '#aec7fd'
  secondary: '#006d30'
  on-secondary: '#ffffff'
  secondary-container: '#92f5a4'
  on-secondary-container: '#007233'
  tertiary: '#2a1200'
  on-tertiary: '#ffffff'
  tertiary-container: '#492400'
  on-tertiary-container: '#de7b0e'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#d8e2ff'
  primary-fixed-dim: '#aec7fd'
  on-primary-fixed: '#001a41'
  on-primary-fixed-variant: '#2d4674'
  secondary-fixed: '#95f8a7'
  secondary-fixed-dim: '#79db8d'
  on-secondary-fixed: '#00210a'
  on-secondary-fixed-variant: '#005323'
  tertiary-fixed: '#ffdcc3'
  tertiary-fixed-dim: '#ffb77d'
  on-tertiary-fixed: '#2f1500'
  on-tertiary-fixed-variant: '#6e3900'
  background: '#faf8ff'
  on-background: '#131b2e'
  surface-variant: '#dae2fd'
typography:
  headline-lg:
    fontFamily: Inter
    fontSize: 32px
    fontWeight: '800'
    lineHeight: 40px
    letterSpacing: -0.02em
  headline-lg-mobile:
    fontFamily: Inter
    fontSize: 26px
    fontWeight: '800'
    lineHeight: 32px
    letterSpacing: -0.01em
  headline-md:
    fontFamily: Inter
    fontSize: 22px
    fontWeight: '700'
    lineHeight: 28px
    letterSpacing: -0.01em
  headline-sm:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: '700'
    lineHeight: 24px
    letterSpacing: 0em
  body-lg:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '500'
    lineHeight: 24px
    letterSpacing: 0.01em
  body-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 22px
    letterSpacing: 0.01em
  body-sm:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: '500'
    lineHeight: 18px
    letterSpacing: 0.015em
  label-lg:
    fontFamily: Inter
    fontSize: 15px
    fontWeight: '700'
    lineHeight: 20px
    letterSpacing: 0.02em
  label-md:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: '700'
    lineHeight: 18px
    letterSpacing: 0.03em
  label-sm:
    fontFamily: Inter
    fontSize: 11px
    fontWeight: '700'
    lineHeight: 14px
    letterSpacing: 0.04em
rounded:
  sm: 0.125rem
  DEFAULT: 0.25rem
  md: 0.375rem
  lg: 0.5rem
  xl: 0.75rem
  full: 9999px
spacing:
  gutter: 1rem
  gutter-mobile: 0.75rem
  margin: 1.5rem
  margin-mobile: 1rem
  space-xs: 0.25rem
  space-sm: 0.5rem
  space-md: 0.75rem
  space-lg: 1rem
  space-xl: 1.5rem
---

## Brand & Style

The design system establishes a high-utility, community-driven civic interface crafted specifically for rapid readability under harsh outdoor direct sunlight and smooth execution on mid-tier mobile hardware. It prioritizes instant visual verification over decorative embellishment, providing drivers maneuvering through urban corridors with an unmistakable, dependable feed of resource availability.

### Brand Personality & Emotional Baseline
- **Civic Trust & Authority:** Reassures users through solid, grounded color anchors that feel public-utility-grade and dependable.
- **Urgent Clarity:** Communicates station readiness in fractions of a second without visual ambiguity.
- **Community Solidarism:** Straightforward, accessible, and unpretentious; built by and for urban commuters navigating resource shortages.

### Design Movement & Visual Style
- **High-Contrast Utilitarian Flat:** Pure flat graphic planes, solid-fill badges, sharp division rules, and zero GPU-heavy visual treatments (no soft blurs, no translucent frosted backdrops, no multi-stop gradient meshes).
- **Physical Road Signage Metaphor:** Leverages the clarity of transit wayfinding systems—employing crisp boundaries, oversized glanceable indicators, and strict dual-coding (color coupled with explicit iconography and text labels) to eliminate misinterpretation in outdoor glare.

## Colors

The palette is engineered for maximum outdoor contrast ratios (exceeding WCAG AAA for key data points) to remain legible across varied mobile displays under intense equatorial daylight.

### Functional Palette Architecture
- **Primary Brand Anchor (`#0F2C59`):** Deep civic navy applied to top app bars, primary actions, and navigational markers to establish institutional authority and structural reliability.
- **Status: Available / Has Fuel (`#15803D`):** Rich, punchy green with high chroma balance against light backgrounds; always paired with a bold checkmark icon.
- **Status: Congested / Long Queue (`#D97706`):** High-alert warm amber signaling wait times; always paired with a time or queue icon.
- **Status: Depleted / Out of Fuel (`#DC2626`):** Uncompromising crimson red marking total unavailability; always paired with a ban or diagonal slash icon.
- **Status: Stale / Unverified (>4 Hours) (`#64748B`):** Muted slate gray indicating degraded data confidence; always paired with a faded clock or query symbol.

### Foundation & Surfaces
- **Canvas Base (`#F8FAFC`):** Cool crisp off-white preventing display glare while maintaining clean contrast against saturated indicators.
- **Card & Tile Surface (`#FFFFFF`):** Pure white container base.
- **Structural Dividers & Outlines (`#CBD5E1` & `#E2E8F0`):** Sharp mechanical separation lines that maintain structure without relying on drop shadows.
- **Primary Text & Headings (`#0F172A`):** Deep slate-black providing near-maximum legibility against `#FFFFFF` and `#F8FAFC`.
- **Secondary Supportive Text (`#475569`):** High-contrast neutral slate for secondary metadata, ensuring readability under low screen brightness settings.

## Typography

The type stack is standardized on `Inter`, selected for its tall x-height, open apertures, and robust rendering engine that avoids stroke collapse on entry-level TFT/IPS mobile panels. 

### Localization & Amharic Readiness
- Set line heights intentionally generous (minimum 1.4x for body, 1.25x for display) to accommodate vertical diacritics and taller ascender/descender metrics when toggled to Ethiopic (Fidel) script fonts (e.g., Noto Sans Ethiopic or Nyala).
- All numbers, pricing tiers, and queue timestamps utilize tabular lining numerals (`tnum`) to keep rapidly updating community reports vertically aligned.
- Avoid ultra-thin or hairline weights completely; body text defaults to weight 500 (Medium) rather than 400 (Regular) in mobile interfaces to fight sunlight washout.

## Layout & Spacing

The layout philosophy uses a disciplined, single-column fluid mobile-first architecture that snaps cleanly to a max-width container (640px) on tablet and desktop viewports, avoiding excessive eye travel.

### Touch Ergonomics & Safety Constraints
- **Absolute 48px Minimum Touch Target Rule:** All actionable elements—including filter chips, voting arrows, bookmark toggles, segmented tabs, and map pin hitboxes—must occupy an interactive footprint of at least 48×48 physical device points, even if the visible glyph or chip is visually more compact.
- **Thumb Zone Layout:** Critical primary operations (e.g., "Report Fuel Update", "Nearest Available Station") are pinned to a bottom dock with safe-area hardware insets.
- **Rhythm & Flow:** Spacing follows a 4px/8px modular scale. Vertical spacing between station cards uses `space-md` (12px), creating a dense, scan-friendly dashboard while preserving clear distinct boundaries.

## Elevation & Depth

To guarantee instantaneous DOM rendering and preserve battery life across mid-range Android devices, visual depth is achieved exclusively through flat surface stratification and contrasting boundary lines.

### Depth Hierarchy Rules
- **No Diffused Shadowing:** Drop shadows (`box-shadow`) are prohibited across cards, badges, and list entries. They create visual noise and degrade contrast under direct sunlight.
- **Level 0 (App Canvas):** Base `#F8FAFC`.
- **Level 1 (Station Cards, Static Bars):** Solid `#FFFFFF` enclosed by a 1px solid stroke in `#CBD5E1`.
- **Level 2 (Active/Pressed States & Focus):** Solid `#FFFFFF` reinforced by a 2px stroke in `#0F2C59` or the matching semantic status token.
- **Level 3 (Modal Bottom Sheets & Flyouts):** Solid `#FFFFFF` resting on top of a dark 50% opacity neutral scrim (`#0F172A80`), delineated with a continuous 1.5px top border in `#94A3B8`.

## Shapes

The design system employs a soft, structural geometric rhythm (`roundedness: 1`). Corners are gently eased at `0.25rem` (4px) to retain an industrial, instrument-panel aesthetic that feels precise and rugged.

### Corner Radius Mapping
- **Status Indicators, Badges & Micro-Pills:** 4px radius (`rounded-sm`).
- **Station Cards, Form Controls & Bottom Sheets:** 8px radius (`rounded-lg`).
- **Floating Action Buttons & Round Marker Nodes:** Pure circle (`rounded-full`) exclusively used when the component represents a directional pointer, geolocation marker, or fixed circular utility trigger.

## Components

### 1. Fuel Availability Status Badges
- **Form:** Solid rectangular block (minimum 36px height, full-width or compact tag) with a 4px border radius.
- **Dual Coding Requirement:** Every status badge MUST feature both the icon and the text label:
  - *Available:* `#15803D` background, `#FFFFFF` text, bold `Checkmark` icon.
  - *Long Queue:* `#D97706` background, `#FFFFFF` text, bold `Clock` icon + queue estimate (e.g., "Queue: 45m+").
  - *Empty:* `#DC2626` background, `#FFFFFF` text, bold `Ban` icon.
  - *Stale:* `#64748B` background, `#FFFFFF` text, bold `Clock-Question` icon + elapsed time (e.g., "Reported 5h ago").

### 2. Station List Cards
- **Structure:** Level 1 surface (`#FFFFFF`) with 1px `#CBD5E1` border and 8px border radius.
- **Layout:** Two-row hierarchy. Row 1 features Station Brand Name (Bold 18px), neighborhood/sub-city (13px `#475569`), and distance (in km, tabular lining). Row 2 features the full-width Fuel Availability Status Badge with rapid inline confirmation vote counters ("Confirm" / "Dispute").
- **Spacing:** Inner padding locked to `space-lg` (16px).

### 3. Action Buttons
- **Primary Action (e.g., "Submit Update"):** Minimum height 48px, background `#0F2C59`, text `#FFFFFF`, font `label-lg`, 8px corner radius. On active press: shifts to `#0B1F3F` with zero transition lag.
- **Secondary Action (e.g., "Directions / Map"):** Minimum height 48px, background `#FFFFFF`, 1.5px border `#0F2C59`, text `#0F2C59`.
- **Tertiary Action (Ghost):** Background transparent, 48px touch target container, text `#0F2C59`, underline or icon-only.

### 4. Segmented Filters & Filter Chips
- **Container:** Horizontal scroll or flex container with 48px target zone.
- **Inactive Chip:** `#FFFFFF` background, 1px `#CBD5E1` stroke, `#0F172A` text.
- **Selected Chip:** `#0F2C59` background, `#FFFFFF` text, bold font weight.
- **Fuel Type Toggles:** High-contrast toggle group for "Benzine" (Petrol) vs. "Nafta" (Diesel).

### 5. Input Fields & Form Controls
- **Height:** Exactly 48px minimum height.
- **Borders:** 1.5px solid `#94A3B8` resting state, shifting to 2px solid `#0F2C59` on focus.
- **Background:** `#FFFFFF`.
- **Helper & Timestamp Text:** High-contrast `#475569` font `body-sm`.

### 6. Map Marker Pins
- **Visual:** High-contrast teardrop or pill node containing the active status color with a 2px crisp white border. Minimum hit diameter: 48×48px. Includes visible fuel icon or queue gauge without requiring tap expansion.