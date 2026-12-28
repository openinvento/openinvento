import { useEffect, useRef } from 'react'

export default function StandaloneTopCover() {
  const coverRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const cover = coverRef.current
    if (!cover) return

    cover.style.top = '5px'
    const frame = requestAnimationFrame(() => {
      cover.style.top = '0px'
    })

    return () => cancelAnimationFrame(frame)
  }, [])

  return <div ref={coverRef} className="standalone-top-cover" aria-hidden="true" />
}
