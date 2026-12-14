// Navbar layout constants (specs/017 research R3/R4).
import { theme } from '../../styles/theme';

/** Fixed width of the project selector, in px. */
export const PROJECT_SWITCHER_WIDTH = 180;

/** At or below this width the navbar hides its labels (icons only), in px. */
export const NAVBAR_COMPACT_MAX = theme.breakpoints.lg;

/** At or below this width the selector may shrink and the group centers in the free space, in px. */
export const NAVBAR_NARROW_MAX = theme.breakpoints.xs;
