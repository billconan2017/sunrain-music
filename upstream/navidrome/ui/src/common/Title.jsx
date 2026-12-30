import React from 'react'
import { useTranslate } from 'react-admin'
import { APP_NAME } from '../consts'

export const Title = ({ subTitle, args }) => {
  const translate = useTranslate()
  const text = translate(subTitle, { ...args, _: subTitle })

  return <span>{text || APP_NAME}</span>
}
