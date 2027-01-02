// x3reg: tiny debug module to read/write MMIO registers of the X3 SoC (host side bring-up helper)
#include <linux/module.h>
#include <linux/kernel.h>
#include <linux/io.h>
#include <linux/moduleparam.h>

static unsigned long base = 0x1fb50000;
static unsigned int span = 0x2600;
static unsigned long off;
static unsigned int val;
static int wr;
module_param(base, ulong, 0444);
module_param(span, uint, 0444);
module_param(off, ulong, 0444);
module_param(val, uint, 0444);
module_param(wr, int, 0444);
MODULE_PARM_DESC(base, "physical base");
MODULE_PARM_DESC(off, "register offset from base");
MODULE_PARM_DESC(val, "value to write (wr=1)");
MODULE_PARM_DESC(wr, "1=write val then read back");

static int __init x3reg_init(void)
{
	void __iomem *b;
	u32 old, nw;

	b = ioremap(base, span);
	if (!b)
		return -ENOMEM;
	old = readl(b + off);
	if (wr) {
		writel(val, b + off);
		mb();
		nw = readl(b + off);
	} else {
		nw = old;
	}
	pr_info("x3reg: base=0x%lx off=0x%lx old=0x%08x new=0x%08x wr=%d\n",
		base, off, old, nw, wr);
	iounmap(b);
	return 0;
}
static void __exit x3reg_exit(void) {}
module_init(x3reg_init);
module_exit(x3reg_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("X3 MMIO register peek/poke");
