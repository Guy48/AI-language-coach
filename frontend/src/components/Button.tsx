import type { ComponentProps } from 'react'

const LOOKS = {
  primary: 'bg-ink text-paper enabled:hover:opacity-85',
  quiet: 'border border-edge bg-paper text-ink enabled:hover:border-ink',
}

export function Button({
  look = 'primary',
  ...props
}: ComponentProps<'button'> & { look?: keyof typeof LOOKS }) {
  return (
    <button
      type="button"
      {...props}
      className={`min-h-11.5 px-5 font-bold disabled:cursor-not-allowed disabled:opacity-45 ${LOOKS[look]}`}
    />
  )
}
