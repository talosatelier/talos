// Whether the page shows what the electrical rules say. It goes with `WITH_RULES`, of the program (workers/talos_trabajadores/electronics/__init__.py),
// which says whether they look at the design at all: a test asks for the two to agree (contracts/pruebas/test_electronics.py). With `false`, nothing of what they find gets into the page
// (`index`, related.ts), not even to be counted, and above the design it always says that nobody has checked it: of rules that may miss a
// danger, «nothing found» would be read as «it is right».
export const RULES: boolean = false
