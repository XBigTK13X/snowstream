import { C, useAppContext } from 'snowstream'

export default function AdminListPage(props) {
    const { apiClient, routes } = useAppContext()
    const { navPush } = C.useSnowContext()
    const [items, setItems] = C.React.useState(null)

    C.React.useEffect(() => {
        let mounted = true
        let timer
        const refresh = async () => {
            try {
                const response = await props.loadItems(apiClient)
                if (mounted) {
                    setItems(response ?? [])
                }
            } finally {
                if (mounted && props.refreshInterval) {
                    timer = setTimeout(refresh, props.refreshInterval)
                }
            }
        }
        refresh()
        return () => {
            mounted = false
            clearTimeout(timer)
        }
    }, [apiClient, props.refreshInterval])

    if (items === null) {
        return <C.SnowText>Loading {props.kind}s...</C.SnowText>
    }

    const renderItem = (item, itemIndex) => {
        const detail = props.itemDetail?.(item)
        const button = (
            <C.SnowTextButton
                title={props.itemTitle ? props.itemTitle(item) : item.name}
                onPress={navPush({
                    path: props.editPath(routes),
                    params: props.editParams(item)
                })}
            />
        )
        return detail ? (
            <C.SnowView>
                {button}
                <C.SnowText center>{detail}</C.SnowText>
            </C.SnowView>
        ) : button
    }

    return (
        <>
            <C.SnowGrid>
                <C.SnowTextButton
                    focusStart
                    focusKey='page-entry'
                    title={`Create new ${props.kind}`}
                    onPress={navPush({
                        path: props.editPath(routes)
                    })}
                />
            </C.SnowGrid>
            {items?.length ? (
                <>
                    <C.SnowLabel center>{items.length} {props.kind}s found</C.SnowLabel>
                    <C.SnowGrid
                        focusKey="item-list"
                        items={items}
                        renderItem={renderItem}
                    />
                </>
            ) : null}
        </>
    )

    return null
}
