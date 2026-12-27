#include "utm.h"
#define MIN(a,b) ((a)<(b)?(a):(b))
#include "uth.h"
#include "uta.h"
#include "utk.h"
// utg mesh|hull IN OUT [REBUILT]: write the coded file, optionally the decoder's output
static void put(FILE*o,u32 v){fwrite(&v,4,1,o);}
static u8*one(int kind,const u8*in,long z,size_t*len,u8*out);
// Large shapes are cut into slices of 16384 triangles or 131072 words, coded apart so that cores can share the work.
static int slices(int kind,const u8*in,long z,long*cut){int n=0;cut[0]=0;if(kind=='m'){long k=16384L*96;for(long a=k;a+k/2<z;a+=k)cut[++n]=a;}
 else{size_t at=0,nw=z/4,last=0;const u32*w=(const u32*)in;while(at<nw){if(at-last>=131072&&nw-at>65536){cut[++n]=at*4;last=at;}at+=1+(size_t)w[at]*4;}}cut[++n]=z;return n;}
int main(int c,char**v){if(c<4)return 2;FILE*f=fopen(v[2],"rb");if(!f)return 2;fseek(f,0,2);long z=ftell(f);rewind(f);u8*in=calloc(1,z+64);if(fread(in,1,z,f)!=(size_t)z)return 2;fclose(f);
 FILE*o=fopen(v[3],"wb");u8*out=calloc(1,z+64);
 if(v[1][0]!='a'&&v[1][0]!='k'){int kind=v[1][0];if(kind!='m'&&kind!='h'&&kind!='c')return 2;if(z%(kind=='m'?96:4))return 3;long cut[4096];int n=slices(kind,in,z,cut);u8*bl[4096];size_t ln[4096];
  for(int i=0;i<n;i++)if(!(bl[i]=one(kind,in+cut[i],cut[i+1]-cut[i],&ln[i],out+cut[i])))return 4;
  if(n>1){fwrite("UTP1",1,4,o);put(o,z);put(o,n);for(int i=0;i<n;i++)put(o,ln[i]);}for(int i=0;i<n;i++)fwrite(bl[i],1,ln[i],o);}
 else if(v[1][0]=='k'){ // k BONES,HEAD
  int B=strtol(v[1]+1,0,10),H=strtol(strchr(v[1],',')+1,0,10);if(B<1||B>255||(z-H)%(24*B))return 3;int N=(z-H)/24/B;if(N>65535)return 3;
  Rc r={.range=~0u};clips(&r,(u16*)(in+H),N,B,.00012,.003);for(int i=0;i<5;i++)shiftlow(&r);u16 k[2]={N,B};
  fwrite("UTK1",1,4,o);put(o,z);put(o,H);fwrite(k,2,2,o);fwrite(in,1,H,o);fwrite(r.b,1,r.n,o);memcpy(out,in,H);
  Rc d={.range=~0u,.dec=1,.b=r.b,.n=r.n};for(int i=0;i<4;i++)d.code=d.code<<8|d.b[d.at++];clips(&d,(u16*)(out+H),N,B,0,0);}
 else if(v[1][0]=='a'){ // argument after 'a': frames,verts pairs
  u16 sh[4096];int ns=0;size_t want=0;for(char*q=v[1]+1;*q&&ns<2048;){sh[ns*2]=strtol(q,&q,10);q++;sh[ns*2+1]=strtol(q,&q,10);if(*q)q++;want+=(size_t)sh[ns*2]*sh[ns*2+1]*8;ns++;}
  if(want!=(size_t)z)return 3;Rc r={.range=~0u};anim(&r,in,sh,ns);for(int i=0;i<5;i++)shiftlow(&r);
  fwrite("UTA1",1,4,o);put(o,z);put(o,ns);put(o,0);fwrite(sh,4,ns,o);fwrite(r.b,1,r.n,o);
  Rc d={.range=~0u,.dec=1,.b=r.b,.n=r.n};for(int i=0;i<4;i++)d.code=d.code<<8|d.b[d.at++];anim(&d,out,sh,ns);}
 fclose(o);if(c>4){o=fopen(v[4],"wb");fwrite(out,1,z,o);fclose(o);}return 0;}
static void wr(u8**p,u32 v){memcpy(*p,&v,4);*p+=4;}
static u8*one(int kind,const u8*in_,long z,size_t*len,u8*out){u8*in=calloc(1,z+64);memcpy(in,in_,z);u8*r_=0,*p;
 if(kind=='m'){int n=z/32;size_t L;u8*b=enc((float*)in,n,&L);r_=p=malloc(8+L);memcpy(p,"UTM1",4);p+=4;wr(&p,n);memcpy(p,b,L);*len=8+L;dec(b,L,(float*)out,n);free(b);}
 else{float*tri=calloc(z/84+2,96);int nt,n2;Rc r={.range=~0u};hulls(&r,(u32*)in,z/4,tri,&nt);for(int i=0;i<5;i++)shiftlow(&r);size_t B=0;u8*tb=0;if(nt)tb=enc(tri,nt*3,&B);
  r_=p=malloc(16+r.n+B);memcpy(p,"UTH1",4);p+=4;wr(&p,z/4);wr(&p,nt);wr(&p,r.n);memcpy(p,r.b,r.n);p+=r.n;if(nt)memcpy(p,tb,B);*len=16+r.n+B;
  u8*tmp=calloc(1,z+64);float*td=calloc(z/84+2,96);if(nt)dec(tb,B,td,nt*3);Rc d={.range=~0u,.dec=1,.b=r.b,.n=r.n};for(int i=0;i<4;i++)d.code=d.code<<8|d.b[d.at++];hulls(&d,(u32*)tmp,z/4,td,&n2);if(n2!=nt)return 0;memcpy(out,tmp,z);free(tmp);free(td);free(tri);}
 free(in);return r_;}
