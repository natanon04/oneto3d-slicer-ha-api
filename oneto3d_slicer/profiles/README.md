# Profile catalog (development seed)

JSON files here back the **API profile catalog** and automated tests on Mac.

They are **not** exports from OrcaSlicer v2.4.2 and are **not** production machine presets.

Production worker quote slices use **flattened Bambu Studio A1 presets** in `profiles/quote/`, not the thinner Orca 2.4.2 bundled JSON. Those files are generated from Bambu Studio 02.07.01.62 so gram quotes stay aligned with the slicer the shop uses to print. Process files set Textured PEI, `precise_outer_wall=0`, and `skirt_loops=2`.

If `profiles/quote/` is missing, the image build falls back to flattened presets from the pinned Orca AppImage — see `docs/LINUX_AMD64_REAL_ORCA_CHECKLIST.md`.
