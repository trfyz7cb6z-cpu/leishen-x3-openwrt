// x3poke: write/read arbitrary 32-bit words at a physical address (for FOE shadow / table experiments)
#include <linux/module.h>
#include <linux/kernel.h>
#include <linux/io.h>
#include <linux/moduleparam.h>

static unsigned long addr;
static unsigned int words[32];
static int nwords;
static unsigned int nrd;

module_param(addr, ulong, 0444);
module_param_array(words, uint, &nwords, 0444);
module_param(nrd, uint, 0444);

static int __init x3poke_init(void)
{
	unsigned long page;
	void __iomem *base;
	int i;

	if (!addr)
		return -EINVAL;
	page = addr & PAGE_MASK;
	base = ioremap(page, 0x3000);
	if (!base)
		return -ENOMEM;

	if (nwords) {
		for (i = 0; i < nwords; i++)
			writel(words[i], base + (addr - page) + i * 4);
		wmb();
		for (i = 0; i < nwords; i++)
			pr_info("x3poke: w[%02d] @%#lx = %08x\n", i, addr + i * 4,
				readl(base + (addr - page) + i * 4));
	} else if (nrd) {
		for (i = 0; i < nrd; i++)
			pr_info("x3poke: r[%02d] @%#lx = %08x\n", i, addr + i * 4,
				readl(base + (addr - page) + i * 4));
	}
	iounmap(base);
	return 0;
}

static void __exit x3poke_exit(void) {}

module_init(x3poke_init);
module_exit(x3poke_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("x3poke phys word read/write");
