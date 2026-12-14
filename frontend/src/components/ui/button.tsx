import { Slot } from '@radix-ui/react-slot'
import { cva } from 'class-variance-authority'
import type { ComponentProps } from 'react'

const button = cva('button', { variants: { variant: {
  primary: 'button-primary', secondary: 'button-secondary', ghost: 'button-ghost',
} }, defaultVariants: { variant: 'secondary' } })

// shadcn Button pattern with IAAGP design tokens.
export function Button({ asChild, variant, className, ...props }: ComponentProps<'button'> & {
  asChild?: boolean
  variant?: 'primary' | 'secondary' | 'ghost'
}) {
  const Component = asChild ? Slot : 'button'
  return <Component className={button({ variant, className })} {...props} />
}
