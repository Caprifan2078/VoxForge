#pragma once
#include <cstddef>
#include <string_view>
namespace voxid {
inline constexpr std::wstring_view hardware=L"ROOT\\VoxForgeVirtualMicLab";
inline constexpr std::wstring_view service=L"VoxForgeVirtualMicLab";
inline wchar_t fold(wchar_t c) noexcept {return c>=L'A'&&c<=L'Z'?c+32:c;}
inline bool equal(std::wstring_view a,std::wstring_view b) noexcept {
    if(a.size()!=b.size())return false;
    for(std::size_t i=0;i<a.size();++i)if(fold(a[i])!=fold(b[i]))return false;
    return true;
}
// Require a properly terminated MULTI_SZ; never accept a substring.
inline bool hasHardware(const wchar_t* p,std::size_t count) noexcept {
    if(!p||count<2||p[count-1]||p[count-2])return false;
    bool found=false;std::size_t start=0;
    while(start<count-1){
        std::size_t end=start;while(end<count&&p[end])++end;
        if(end==start||end>=count-1)return false;
        found|=equal({p+start,end-start},hardware);
        start=end+1;
    }
    return start==count-1&&found;
}
struct Side {unsigned count=0;unsigned long adapter=0;};
inline bool onePair(Side render,Side capture) noexcept {
    return render.count==1&&capture.count==1&&render.adapter==capture.adapter;
}
}
