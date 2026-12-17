# ADR 0005 · The factory is a playful isometric world

Accepted on 15 December 2026. Extends [ADR 0002](0002-factory-hub.md)
and [ADR 0004](0004-factory-engine.md).

## Decision

**Entering a factory should feel like entering a construction game.** The factory
has a shared floor, spatial depth and a recognizable flow of material. Anyone who
knows a real production line should be able to follow the path of an order without
knowing Git, YAML or Windmill.

This applies to new views and to changes to the Hub, campus, factory, production
lines, designer and run view. Forms, check logs, tables and source code remain
readable tools next to the game world.

## Binding style reference

The benchmark is the [AI Factory by Deploy Your Startup](https://deploy-your-startup.com/ai-factory/).
Adopt the hall's viewing angle, the matte anthracite floor, almost black belts,
gray machines with simple line icons, warm windows and small monospace labels.
Color stays reserved for signals and details such as the rocket. Avoid high gloss,
glass surfaces, neon and large-area glow effects. Compare the real browser view
with the reference, including when idle.

## Design rules

1. **One continuous world.** The camera moves from the overview into the detail.
   Paths, floor markings, loading areas and the shared isometric perspective make
   sizes and distances understandable. Production lines lie next to each other in
   space. A stack of cards, a flowchart or horizontal rows of machine icons are not
   enough for a factory view. An isometric grid alone does not make a game world.
2. **Build on the existing visual language.** Use the shared
   [factory graphics](../../static/vendor/dys/README.md), the
   [line renderer](../../static/factory-view.js), the rocket and the
   [campus details](../../static/campus-scenery.js). New objects follow their
   projection, light, shadow, scale and materials. Pay attention to the origin of
   the shared files. Do not place a second visual world of interchangeable icons
   next to them.
3. **The work is visible.** Conveyor belts show the direction, switches the
   decision, return paths the rework. At a handoff it must be clear which line gives
   up the workpiece, which one takes it and under which condition. Label the switch
   in everyday language. Show human approvals as recognizable workplaces.
4. **Playful and truthful.** Workpieces, figures, machines, lamps and small
   environmental details bring the factory to life. A working robot, a waiting
   crate or a launched rocket may only indicate real work, waiting times or results.
   When idle, the factory stays recognizable and calm. Show status through shape and
   text as well. Do not invent activity, handoffs or numbers.
5. **Explore and act.** Scrolling, dragging, zooming and the keyboard help people
   find their way. Selecting a machine or line opens its single active order directly.
   For multiple orders, show waiting orders first. Keep routing secondary and
   make editing an explicit action. Lists and direct links remain as quick access. Updates must
   neither move users while they explore nor lose their selection. Respect reduced
   motion and check narrow touchscreens.

## What the world represents

The factory floor reads the effective configuration. The run view shows the line
saved at the time and the decisions actually made. A switch drawn today does not
prove an earlier automatic handoff. Lines without a connection stay independent.
There are no invented transport routes between independent factories.

## Acceptance before the release

- Open the real view on desktop and mobile and check screenshots. Are machines,
  distances and paths understandable at normal zoom? Do signs, texts, controls or
  whole lines cover each other?
- With mouse, keyboard and touch, find a line, select a station, follow a switch and
  return to the overview.
- Check a direct completion and a handoff to a second line. For a waiting approval,
  open the right order. Include idle state and reduced motion.
- In the PR, name the views checked and any deviations. A green functional test alone
  does not prove design quality.
