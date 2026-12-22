"""Insert an ICO as Windows PE icon resources, retaining the manifest."""
import struct

import pefile


def patch_icon(prefix, ico):
    pe = pefile.PE(data=bytes(prefix))
    tree = {}
    for category in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if category.id in (3, 14):
            continue
        if category.name is not None:
            raise ValueError('Unexpected named resource category')
        tree[category.id] = {}
        for item in category.directory.entries:
            if item.name is not None:
                raise ValueError('Unexpected named resource')
            tree[category.id][item.id] = {}
            for language in item.directory.entries:
                leaf = language.data.struct
                tree[category.id][item.id][language.id] = pe.get_data(leaf.OffsetToData, leaf.Size)
    reserved, kind, count = struct.unpack_from('<HHH', ico)
    if (reserved, kind) != (0, 1) or not count:
        raise ValueError('Invalid ICO')
    group = bytearray(struct.pack('<HHH', 0, 1, count))
    tree[3] = {}
    for index in range(count):
        width, height, colors, zero, planes, bits, size, offset = struct.unpack_from('<BBBBHHII', ico, 6 + index * 16)
        image = ico[offset:offset + size]
        if len(image) != size:
            raise ValueError('Truncated icon')
        tree[3][index + 1] = {1033: image}
        group.extend(struct.pack('<BBBBHHIH', width, height, colors, zero, planes, bits, size, index + 1))
    tree[14] = {1: {1033: bytes(group)}}
    def align(value, alignment):
        return (value + alignment - 1) // alignment * alignment
    section_alignment = pe.OPTIONAL_HEADER.SectionAlignment
    file_alignment = pe.OPTIONAL_HEADER.FileAlignment
    last = pe.sections[-1]
    new_rva = align(last.VirtualAddress + max(last.Misc_VirtualSize, last.SizeOfRawData), section_alignment)
    resources = bytearray()
    leaves = []
    def directory(children):
        offset = len(resources)
        resources.extend(struct.pack('<IIHHHH', 0, 0, 0, 0, 0, len(children)))
        resources.extend(b'\0' * (len(children) * 8))
        for index, (identifier, value) in enumerate(sorted(children.items())):
            if isinstance(value, dict):
                target = directory(value) | 0x80000000
            else:
                target = len(resources)
                resources.extend(b'\0' * 16)
                leaves.append((target, value))
            struct.pack_into('<II', resources, offset + 16 + index * 8, identifier, target)
        return offset
    directory(tree)
    for record, image in leaves:
        resources.extend(b'\0' * (-len(resources) % 4))
        struct.pack_into('<IIII', resources, record, new_rva + len(resources), len(image), 0, 0)
        resources.extend(image)
    section_header = last.get_file_offset() + 40
    if section_header + 40 > pe.OPTIONAL_HEADER.SizeOfHeaders:
        raise ValueError('No room for an additional PE section')
    output = bytearray(prefix)
    output.extend(b'\0' * (-len(output) % file_alignment))
    raw_offset = len(output)
    raw_size = align(len(resources), file_alignment)
    output.extend(resources)
    output.extend(b'\0' * (raw_size - len(resources)))
    struct.pack_into('<8sIIIIIIHHI', output, section_header, b'.kicon\0\0', len(resources), new_rva, raw_size, raw_offset, 0, 0, 0, 0, 0x40000040)
    struct.pack_into('<H', output, pe.FILE_HEADER.get_field_absolute_offset('NumberOfSections'), pe.FILE_HEADER.NumberOfSections + 1)
    struct.pack_into('<I', output, pe.OPTIONAL_HEADER.get_field_absolute_offset('SizeOfImage'), align(new_rva + len(resources), section_alignment))
    struct.pack_into('<I', output, pe.OPTIONAL_HEADER.get_field_absolute_offset('SizeOfInitializedData'), pe.OPTIONAL_HEADER.SizeOfInitializedData + raw_size)
    struct.pack_into('<I', output, pe.OPTIONAL_HEADER.get_field_absolute_offset('CheckSum'), 0)
    struct.pack_into('<II', output, pe.OPTIONAL_HEADER.DATA_DIRECTORY[2].get_file_offset(), new_rva, len(resources))
    check = pefile.PE(data=bytes(output))
    assert check.OPTIONAL_HEADER.DATA_DIRECTORY[2].VirtualAddress == new_rva
    groups = next(e for e in check.DIRECTORY_ENTRY_RESOURCE.entries if e.id == 14)
    leaf = groups.directory.entries[0].directory.entries[0].data.struct
    assert check.get_data(leaf.OffsetToData, leaf.Size) == bytes(group)
    return bytes(output)
