from pathlib import Path
import json
from settings import option, ui

CLIENTS = {key: Path(value).resolve() for key in ('TQ', 'Eden')
           if (value := option('RECORDER_' + key.upper()))
           and Path(value).name.lower() == 'exefile.exe' and Path(value).is_file()}
PREFIX={'TQ':'TQ','Eden':'Local'}
LABEL={'TQ':'Tranquility','Eden':'Eden','unknown':ui('Unknown source', 'Источник неизвестен')}

def named_source(name):
    for source,prefix in PREFIX.items():
        if name.casefold().startswith(prefix.casefold()+'-'):return source
    return 'unknown'

def source_info(folder):
    file=folder/'capture.json'
    cap=json.loads(file.read_text(encoding='utf-8-sig')) if file.exists() else {}
    name=named_source(folder.name)
    source=cap.get('clientSource')
    if source is None:
        return dict(clientSource=name,sourceProof='legacy-name')
    if source not in PREFIX or name not in ('unknown',source):
        raise ValueError(ui('The client source does not match the recording name', 'Конфликт источника клиента и имени записи'))
    if 'clientPath' in cap and source in CLIENTS:
        if Path(cap['clientPath']) != CLIENTS[source]:
            raise ValueError(ui('The recording belongs to a different client installation.', 'Запись относится к другой установке клиента.'))
        return dict(clientSource=source,sourceProof='process-path',clientPid=cap['pid'])
    return dict(clientSource=source,sourceProof='capture',clientPid=cap['pid'])

def label(folder):
    info=source_info(folder)
    return LABEL[info['clientSource']]+(ui(' (inferred from folder name)', ' (по имени папки)') if info['sourceProof']=='legacy-name' else '')
