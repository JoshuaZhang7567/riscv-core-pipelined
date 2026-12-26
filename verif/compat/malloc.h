// macOS has no <malloc.h>, which UVM's DPI code (uvm_dpi.h) includes.
// malloc and free come from <stdlib.h> on every platform, so this works on
// Linux too.
#include <stdlib.h>
